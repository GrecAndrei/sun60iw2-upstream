// SPDX-License-Identifier: GPL-2.0-only
/*
 * Remoteproc driver for the XuanTie E902 core of the Allwinner A733
 *
 * The firmware, the vrings and the buffers are all in SRAM A2.
 */

#include <linux/atomic.h>
#include <linux/bitops.h>
#include <linux/clk.h>
#include <linux/device.h>
#include <linux/err.h>
#include <linux/io.h>
#include <linux/mailbox_client.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/property.h>
#include <linux/remoteproc.h>
#include <linux/reset.h>
#include <linux/sizes.h>
#include <linux/spinlock.h>
#include <linux/workqueue.h>

#include "remoteproc_internal.h"

/* Start address of the E902, written before the core is released. */
#define E902_STA_ADD_REG	0x0204

#define E902_CORE_RST_RELEASE	BIT(0)

/* The E902 sees SRAM A2, which starts at 0x44000 for Linux, at 0x40004000 */
#define E902_SRAM_DA_OFFSET	0x3ffc0000U
#define E902_SRAM_MIN_SIZE	0x30000U

/* Where the firmware is, at the start of SRAM A2 */
#define E902_FW_SRAM_SIZE	0x10000U

struct sun60i_e902_carveout {
	const char *name;
	u32 offset;
	u32 size;
	bool map;
};

/* Offsets from the start of the SRAM window. Together they fill 192 KiB. */
static const struct sun60i_e902_carveout sun60i_e902_carveouts[] = {
	{ "sram", 0, E902_FW_SRAM_SIZE, true },
	{ "vdev0vring0", 0x10000, 0x2000, true },
	{ "vdev0vring1", 0x12000, 0x2000, true },
	{ "vdev0buffer", 0x14000, 0x1c000, false },
};

struct sun60i_e902_rproc {
	struct rproc *rproc;
	struct device *dev;
	void __iomem *cfg_base;
	void __iomem *core_rst_reg;
	phys_addr_t sram_pa;
	u32 sram_da;
	struct clk *core_clk;
	struct clk *bus_clk;
	struct clk *riscv_clk;
	struct reset_control *cfg_rst;
	struct mbox_client mbox_client;
	struct mbox_chan *mbox_chan;
	spinlock_t kick_lock;	/* one message at a time */
	struct workqueue_struct *wq;
	struct work_struct vq_work;
	atomic_t pending_vqs;
	bool has_mbox;
};

/*
 * The mailbox core holds these pointers until tx done, so they cannot be
 * stack variables.
 */
static const u32 sun60i_e902_vq_msgs[2] = { 0, 1 };

static void sun60i_e902_core_reset_set(struct sun60i_e902_rproc *priv,
				       bool release)
{
	u32 val;

	val = readl(priv->core_rst_reg);
	if (release)
		val |= E902_CORE_RST_RELEASE;
	else
		val &= ~E902_CORE_RST_RELEASE;
	writel(val, priv->core_rst_reg);
	/* Flush the write */
	readl(priv->core_rst_reg);
}

static void sun60i_e902_vq_work(struct work_struct *work)
{
	struct sun60i_e902_rproc *priv =
		container_of(work, struct sun60i_e902_rproc, vq_work);
	unsigned long mask;
	unsigned int vqid;

	mask = atomic_xchg(&priv->pending_vqs, 0);
	for_each_set_bit(vqid, &mask, 32) {
		if (rproc_vq_interrupt(priv->rproc, vqid) == IRQ_NONE)
			dev_dbg(&priv->rproc->dev,
				"no message found in vq%u\n", vqid);
	}
}

static void sun60i_e902_mbox_rx(struct mbox_client *cl, void *data)
{
	struct sun60i_e902_rproc *priv =
		container_of(cl, struct sun60i_e902_rproc, mbox_client);
	u32 vqid = *(u32 *)data;

	/* pending_vqs has one bit per vqid. */
	if (vqid < 32) {
		atomic_or(BIT(vqid), &priv->pending_vqs);
		queue_work(priv->wq, &priv->vq_work);
	}
}

static int sun60i_e902_mem_alloc(struct rproc *rproc,
				 struct rproc_mem_entry *mem)
{
	void __iomem *va;

	va = ioremap_wc(mem->dma, mem->len);
	if (!va)
		return -ENOMEM;

	if (strstarts(mem->name, "vdev"))
		memset_io(va, 0, mem->len);

	mem->va = (void __force *)va;
	mem->is_iomem = true;
	return 0;
}

static int sun60i_e902_mem_release(struct rproc *rproc,
				   struct rproc_mem_entry *mem)
{
	if (mem->va) {
		iounmap((void __iomem __force *)mem->va);
		mem->va = NULL;
	}
	return 0;
}

static int sun60i_e902_rproc_prepare(struct rproc *rproc)
{
	struct sun60i_e902_rproc *priv = rproc->priv;
	struct device *dev = priv->dev;
	struct rproc_mem_entry *mem;
	int i, ret;

	/* The boot firmware may have left the core running */
	sun60i_e902_core_reset_set(priv, false);

	ret = clk_prepare_enable(priv->bus_clk);
	if (ret)
		return ret;

	ret = clk_prepare_enable(priv->core_clk);
	if (ret)
		goto err_bus_clk;

	ret = clk_prepare_enable(priv->riscv_clk);
	if (ret)
		goto err_core_clk;

	ret = reset_control_deassert(priv->cfg_rst);
	if (ret)
		goto err_riscv_clk;

	if (priv->has_mbox) {
		priv->mbox_chan = mbox_request_channel(&priv->mbox_client, 0);
		if (IS_ERR(priv->mbox_chan)) {
			ret = PTR_ERR(priv->mbox_chan);
			priv->mbox_chan = NULL;
			dev_err(dev, "failed to request mailbox channel: %d\n",
				ret);
			goto err_cfg_rst;
		}
	}

	for (i = 0; i < ARRAY_SIZE(sun60i_e902_carveouts); i++) {
		const struct sun60i_e902_carveout *c = &sun60i_e902_carveouts[i];

		/* The virtio device maps its buffers by itself */
		mem = rproc_mem_entry_init(dev, NULL, priv->sram_pa + c->offset,
					   c->size, priv->sram_da + c->offset,
					   c->map ? sun60i_e902_mem_alloc : NULL,
					   c->map ? sun60i_e902_mem_release : NULL,
					   c->name);
		if (!mem) {
			ret = -ENOMEM;
			goto err_mbox;
		}
		rproc_add_carveout(rproc, mem);
	}

	return 0;

err_mbox:
	if (priv->mbox_chan) {
		mbox_free_channel(priv->mbox_chan);
		priv->mbox_chan = NULL;
	}
err_cfg_rst:
	reset_control_assert(priv->cfg_rst);
err_riscv_clk:
	clk_disable_unprepare(priv->riscv_clk);
err_core_clk:
	clk_disable_unprepare(priv->core_clk);
err_bus_clk:
	clk_disable_unprepare(priv->bus_clk);
	return ret;
}

static int sun60i_e902_rproc_unprepare(struct rproc *rproc)
{
	struct sun60i_e902_rproc *priv = rproc->priv;

	sun60i_e902_core_reset_set(priv, false);

	if (priv->mbox_chan) {
		mbox_free_channel(priv->mbox_chan);
		priv->mbox_chan = NULL;
	}

	atomic_set(&priv->pending_vqs, 0);
	cancel_work_sync(&priv->vq_work);

	reset_control_assert(priv->cfg_rst);
	clk_disable_unprepare(priv->riscv_clk);
	clk_disable_unprepare(priv->core_clk);
	clk_disable_unprepare(priv->bus_clk);

	return 0;
}

static int sun60i_e902_rproc_parse_fw(struct rproc *rproc,
				      const struct firmware *fw)
{
	int ret;

	ret = rproc_elf_load_rsc_table(rproc, fw);
	if (ret == -EINVAL) {
		dev_info(&rproc->dev, "no resource table found in firmware\n");
		return 0;
	}

	return ret;
}

static int sun60i_e902_rproc_start(struct rproc *rproc)
{
	struct sun60i_e902_rproc *priv = rproc->priv;
	u32 entry = lower_32_bits(rproc->bootaddr);

	/* The E902 has the C extension, so 2-byte alignment is enough. */
	if (rproc->bootaddr < priv->sram_da ||
	    rproc->bootaddr >= priv->sram_da + E902_FW_SRAM_SIZE ||
	    !IS_ALIGNED(entry, 2)) {
		dev_err(&rproc->dev, "invalid E902 entry address 0x%llx\n",
			rproc->bootaddr);
		return -EINVAL;
	}

	writel(entry, priv->cfg_base + E902_STA_ADD_REG);
	sun60i_e902_core_reset_set(priv, true);

	return 0;
}

static int sun60i_e902_rproc_stop(struct rproc *rproc)
{
	struct sun60i_e902_rproc *priv = rproc->priv;

	sun60i_e902_core_reset_set(priv, false);
	atomic_set(&priv->pending_vqs, 0);
	cancel_work_sync(&priv->vq_work);

	return 0;
}

static void sun60i_e902_rproc_kick(struct rproc *rproc, int vqid)
{
	struct sun60i_e902_rproc *priv = rproc->priv;
	unsigned long flags;
	int ret;

	if (!priv->mbox_chan)
		return;

	if (vqid < 0 || vqid >= ARRAY_SIZE(sun60i_e902_vq_msgs)) {
		dev_warn_ratelimited(&rproc->dev, "invalid vqid %d\n", vqid);
		return;
	}

	spin_lock_irqsave(&priv->kick_lock, flags);
	if (mbox_chan_tx_slots_available(priv->mbox_chan) == 0) {
		spin_unlock_irqrestore(&priv->kick_lock, flags);
		return;
	}

	ret = mbox_send_message(priv->mbox_chan,
				(void *)&sun60i_e902_vq_msgs[vqid]);
	if (ret >= 0)
		mbox_client_txdone(priv->mbox_chan, 0);
	spin_unlock_irqrestore(&priv->kick_lock, flags);

	if (ret < 0)
		dev_warn_ratelimited(&rproc->dev,
				     "failed to kick vq%d via msgbox: %d\n",
				     vqid, ret);
}

static const struct rproc_ops sun60i_e902_rproc_ops = {
	.prepare		= sun60i_e902_rproc_prepare,
	.unprepare		= sun60i_e902_rproc_unprepare,
	.start			= sun60i_e902_rproc_start,
	.stop			= sun60i_e902_rproc_stop,
	.kick			= sun60i_e902_rproc_kick,
	.load			= rproc_elf_load_segments,
	.parse_fw		= sun60i_e902_rproc_parse_fw,
	.find_loaded_rsc_table	= rproc_elf_find_loaded_rsc_table,
	.sanity_check		= rproc_elf_sanity_check,
	.get_boot_addr		= rproc_elf_get_boot_addr,
};

static int sun60i_e902_rproc_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct sun60i_e902_rproc *priv;
	struct resource *sram_res;
	const char *fw_name = NULL;
	struct rproc *rproc;
	int ret;

	device_property_read_string(dev, "firmware-name", &fw_name);

	rproc = devm_rproc_alloc(dev, dev_name(dev), &sun60i_e902_rproc_ops,
				 fw_name, sizeof(*priv));
	if (!rproc)
		return -ENOMEM;

	/* Boot on request: a start replaces the vendor scp.fex firmware. */
	rproc->auto_boot = false;

	priv = rproc->priv;
	priv->rproc = rproc;
	priv->dev = dev;

	priv->cfg_base = devm_platform_ioremap_resource_byname(pdev, "cfg");
	if (IS_ERR(priv->cfg_base))
		return PTR_ERR(priv->cfg_base);

	priv->core_rst_reg = devm_platform_ioremap_resource_byname(pdev,
								   "core-reset");
	if (IS_ERR(priv->core_rst_reg))
		return PTR_ERR(priv->core_rst_reg);

	sram_res = platform_get_resource_byname(pdev, IORESOURCE_MEM, "sram");
	if (!sram_res)
		return -EINVAL;
	if (resource_size(sram_res) < E902_SRAM_MIN_SIZE) {
		dev_err(dev, "sram window too small (%pa, need %#x)\n",
			&sram_res->start, E902_SRAM_MIN_SIZE);
		return -EINVAL;
	}
	priv->sram_pa = sram_res->start;
	priv->sram_da = (u32)(priv->sram_pa + E902_SRAM_DA_OFFSET);

	priv->core_clk = devm_clk_get(dev, "core");
	if (IS_ERR(priv->core_clk))
		return dev_err_probe(dev, PTR_ERR(priv->core_clk),
				     "failed to get core clock\n");

	priv->bus_clk = devm_clk_get(dev, "bus");
	if (IS_ERR(priv->bus_clk))
		return dev_err_probe(dev, PTR_ERR(priv->bus_clk),
				     "failed to get bus clock\n");

	priv->riscv_clk = devm_clk_get_optional(dev, "riscv");
	if (IS_ERR(priv->riscv_clk))
		return dev_err_probe(dev, PTR_ERR(priv->riscv_clk),
				     "failed to get optional riscv clock\n");

	priv->cfg_rst = devm_reset_control_get_exclusive(dev, "cfg");
	if (IS_ERR(priv->cfg_rst))
		return dev_err_probe(dev, PTR_ERR(priv->cfg_rst),
				     "failed to get cfg reset\n");

	priv->has_mbox = of_property_present(dev->of_node, "mboxes");
	priv->mbox_client.dev = dev;
	priv->mbox_client.rx_callback = sun60i_e902_mbox_rx;
	priv->mbox_client.tx_block = false;
	priv->mbox_client.knows_txdone = true;

	spin_lock_init(&priv->kick_lock);

	priv->wq = alloc_ordered_workqueue("sun60i-e902-rproc", 0);
	if (!priv->wq)
		return -ENOMEM;

	INIT_WORK(&priv->vq_work, sun60i_e902_vq_work);
	atomic_set(&priv->pending_vqs, 0);

	platform_set_drvdata(pdev, rproc);

	ret = rproc_add(rproc);
	if (ret) {
		destroy_workqueue(priv->wq);
		return ret;
	}

	return 0;
}

static void sun60i_e902_rproc_remove(struct platform_device *pdev)
{
	struct rproc *rproc = platform_get_drvdata(pdev);
	struct sun60i_e902_rproc *priv = rproc->priv;

	rproc_del(rproc);
	destroy_workqueue(priv->wq);
}

static const struct of_device_id sun60i_e902_rproc_of_match[] = {
	{ .compatible = "allwinner,sun60i-a733-rproc" },
	{ }
};
MODULE_DEVICE_TABLE(of, sun60i_e902_rproc_of_match);

static struct platform_driver sun60i_e902_rproc_driver = {
	.probe = sun60i_e902_rproc_probe,
	.remove = sun60i_e902_rproc_remove,
	.driver = {
		.name = "sun60i-e902-rproc",
		.of_match_table = sun60i_e902_rproc_of_match,
	},
};
module_platform_driver(sun60i_e902_rproc_driver);

MODULE_DESCRIPTION("Allwinner A733 XuanTie E902 RISC-V remote processor driver");
MODULE_LICENSE("GPL");
