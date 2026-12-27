// SPDX-License-Identifier: GPL-2.0-only
/*
 * Allwinner A733 message box
 *
 * Each processor has a bank of its own with the FIFOs it receives from. To
 * send a message, write to the bank of the other processor.
 */

#include <linux/bitops.h>
#include <linux/clk.h>
#include <linux/device.h>
#include <linux/err.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/mailbox_controller.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/reset.h>
#include <linux/spinlock.h>

#define SUN60I_MSGBOX_NUM_CHANS		4
#define SUN60I_MSGBOX_FIFO_MAX		8

#define SUN60I_MSGBOX_RD_IRQ_EN		0x20
#define SUN60I_MSGBOX_RD_IRQ_STA	0x24
#define SUN60I_MSGBOX_MSG_STA(n)	(0x60 + 0x4 * (n))
#define SUN60I_MSGBOX_MSG_FIFO(n)	(0x70 + 0x4 * (n))

#define SUN60I_MSGBOX_RX_IRQ(n)		BIT(2 * (n))
/* RX_IRQ() for each of the four channels */
#define SUN60I_MSGBOX_RX_IRQ_MASK	0x55U
#define SUN60I_MSGBOX_MSG_NUM_MASK	GENMASK(3, 0)

struct sun60i_msgbox {
	struct mbox_controller controller;
	void __iomem *local_base;
	void __iomem *remote_base;
	spinlock_t lock;	/* protects the interrupt enable register */
};

static inline int sun60i_msgbox_chan_num(struct mbox_chan *chan)
{
	return chan - chan->mbox->chans;
}

static inline struct sun60i_msgbox *to_sun60i_msgbox(struct mbox_chan *chan)
{
	return chan->con_priv;
}

static bool sun60i_msgbox_peek_data(struct mbox_chan *chan)
{
	struct sun60i_msgbox *mbox = to_sun60i_msgbox(chan);
	int n = sun60i_msgbox_chan_num(chan);

	return (readl(mbox->local_base + SUN60I_MSGBOX_MSG_STA(n)) &
		SUN60I_MSGBOX_MSG_NUM_MASK) != 0;
}

static bool sun60i_msgbox_last_tx_done(struct mbox_chan *chan)
{
	struct sun60i_msgbox *mbox = to_sun60i_msgbox(chan);
	int n = sun60i_msgbox_chan_num(chan);

	return (readl(mbox->remote_base + SUN60I_MSGBOX_MSG_STA(n)) &
		SUN60I_MSGBOX_MSG_NUM_MASK) < SUN60I_MSGBOX_FIFO_MAX;
}

static int sun60i_msgbox_send_data(struct mbox_chan *chan, void *data)
{
	struct sun60i_msgbox *mbox = to_sun60i_msgbox(chan);
	int n = sun60i_msgbox_chan_num(chan);
	u32 msg = *(u32 *)data;
	u32 sta;
	int ret;

	/*
	 * Busy-wait: the remoteproc kick sends while holding a spinlock.
	 * Polls every 1 us for up to 100 us.
	 */
	ret = readl_poll_timeout_atomic(mbox->remote_base + SUN60I_MSGBOX_MSG_STA(n),
					sta,
					(sta & SUN60I_MSGBOX_MSG_NUM_MASK) < SUN60I_MSGBOX_FIFO_MAX,
					1, 100);
	if (ret)
		return -EBUSY;

	writel(msg, mbox->remote_base + SUN60I_MSGBOX_MSG_FIFO(n));
	return 0;
}

static irqreturn_t sun60i_msgbox_irq(int irq, void *dev_id)
{
	struct sun60i_msgbox *mbox = dev_id;
	u32 status;
	int n;

	status = readl(mbox->local_base + SUN60I_MSGBOX_RD_IRQ_EN) &
		 readl(mbox->local_base + SUN60I_MSGBOX_RD_IRQ_STA);
	if (!(status & SUN60I_MSGBOX_RX_IRQ_MASK))
		return IRQ_NONE;

	for (n = 0; n < SUN60I_MSGBOX_NUM_CHANS; n++) {
		struct mbox_chan *chan = &mbox->controller.chans[n];

		if (!(status & SUN60I_MSGBOX_RX_IRQ(n)))
			continue;

		while (sun60i_msgbox_peek_data(chan)) {
			u32 msg = readl(mbox->local_base +
					SUN60I_MSGBOX_MSG_FIFO(n));
			mbox_chan_received_data(chan, &msg);
		}

		/* The IRQ can be cleared only once the FIFO is empty. */
		writel(SUN60I_MSGBOX_RX_IRQ(n),
		       mbox->local_base + SUN60I_MSGBOX_RD_IRQ_STA);
	}

	return IRQ_HANDLED;
}

static int sun60i_msgbox_startup(struct mbox_chan *chan)
{
	struct sun60i_msgbox *mbox = to_sun60i_msgbox(chan);
	int n = sun60i_msgbox_chan_num(chan);
	unsigned long flags;
	u32 val;

	while (sun60i_msgbox_peek_data(chan))
		readl(mbox->local_base + SUN60I_MSGBOX_MSG_FIFO(n));
	writel(SUN60I_MSGBOX_RX_IRQ(n),
	       mbox->local_base + SUN60I_MSGBOX_RD_IRQ_STA);

	spin_lock_irqsave(&mbox->lock, flags);
	val = readl(mbox->local_base + SUN60I_MSGBOX_RD_IRQ_EN);
	writel(val | SUN60I_MSGBOX_RX_IRQ(n),
	       mbox->local_base + SUN60I_MSGBOX_RD_IRQ_EN);
	spin_unlock_irqrestore(&mbox->lock, flags);

	return 0;
}

static void sun60i_msgbox_shutdown(struct mbox_chan *chan)
{
	struct sun60i_msgbox *mbox = to_sun60i_msgbox(chan);
	int n = sun60i_msgbox_chan_num(chan);
	unsigned long flags;
	u32 val;

	spin_lock_irqsave(&mbox->lock, flags);
	val = readl(mbox->local_base + SUN60I_MSGBOX_RD_IRQ_EN);
	writel(val & ~SUN60I_MSGBOX_RX_IRQ(n),
	       mbox->local_base + SUN60I_MSGBOX_RD_IRQ_EN);
	spin_unlock_irqrestore(&mbox->lock, flags);

	while (sun60i_msgbox_peek_data(chan))
		readl(mbox->local_base + SUN60I_MSGBOX_MSG_FIFO(n));
	writel(SUN60I_MSGBOX_RX_IRQ(n),
	       mbox->local_base + SUN60I_MSGBOX_RD_IRQ_STA);
}

static const struct mbox_chan_ops sun60i_msgbox_chan_ops = {
	.send_data	= sun60i_msgbox_send_data,
	.startup	= sun60i_msgbox_startup,
	.shutdown	= sun60i_msgbox_shutdown,
	.last_tx_done	= sun60i_msgbox_last_tx_done,
	.peek_data	= sun60i_msgbox_peek_data,
};

static int sun60i_msgbox_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct sun60i_msgbox *mbox;
	struct mbox_chan *chans;
	struct reset_control *local_rst, *remote_rst;
	struct clk *local_clk, *remote_clk;
	int i, irq, ret;

	mbox = devm_kzalloc(dev, sizeof(*mbox), GFP_KERNEL);
	if (!mbox)
		return -ENOMEM;

	chans = devm_kcalloc(dev, SUN60I_MSGBOX_NUM_CHANS, sizeof(*chans),
			     GFP_KERNEL);
	if (!chans)
		return -ENOMEM;

	for (i = 0; i < SUN60I_MSGBOX_NUM_CHANS; i++)
		chans[i].con_priv = mbox;

	mbox->local_base = devm_platform_ioremap_resource_byname(pdev, "local");
	if (IS_ERR(mbox->local_base))
		return PTR_ERR(mbox->local_base);

	mbox->remote_base = devm_platform_ioremap_resource_byname(pdev, "remote");
	if (IS_ERR(mbox->remote_base))
		return PTR_ERR(mbox->remote_base);

	local_clk = devm_clk_get_enabled(dev, "local");
	if (IS_ERR(local_clk))
		return dev_err_probe(dev, PTR_ERR(local_clk),
				     "failed to enable local msgbox clock\n");

	remote_clk = devm_clk_get_enabled(dev, "remote");
	if (IS_ERR(remote_clk))
		return dev_err_probe(dev, PTR_ERR(remote_clk),
				     "failed to enable remote msgbox clock\n");

	local_rst = devm_reset_control_get_exclusive(dev, "local");
	if (IS_ERR(local_rst))
		return dev_err_probe(dev, PTR_ERR(local_rst),
				     "failed to get local msgbox reset\n");

	remote_rst = devm_reset_control_get_exclusive(dev, "remote");
	if (IS_ERR(remote_rst))
		return dev_err_probe(dev, PTR_ERR(remote_rst),
				     "failed to get remote msgbox reset\n");

	/* Never assert the resets again, the firmware may use this block too */
	ret = reset_control_deassert(local_rst);
	if (ret)
		return ret;

	ret = reset_control_deassert(remote_rst);
	if (ret)
		return ret;

	writel(0, mbox->local_base + SUN60I_MSGBOX_RD_IRQ_EN);

	irq = platform_get_irq(pdev, 0);
	if (irq < 0)
		return irq;

	spin_lock_init(&mbox->lock);

	ret = devm_request_irq(dev, irq, sun60i_msgbox_irq, 0,
			       dev_name(dev), mbox);
	if (ret)
		return dev_err_probe(dev, ret, "failed to request msgbox irq\n");

	mbox->controller.dev = dev;
	mbox->controller.ops = &sun60i_msgbox_chan_ops;
	mbox->controller.chans = chans;
	mbox->controller.num_chans = SUN60I_MSGBOX_NUM_CHANS;
	/* No TX-done interrupt here: poll last_tx_done() every 1 ms. */
	mbox->controller.txdone_irq = false;
	mbox->controller.txdone_poll = true;
	mbox->controller.txpoll_period = 1;

	return devm_mbox_controller_register(dev, &mbox->controller);
}

static const struct of_device_id sun60i_msgbox_of_match[] = {
	{ .compatible = "allwinner,sun60i-a733-msgbox" },
	{ /* sentinel */ }
};
MODULE_DEVICE_TABLE(of, sun60i_msgbox_of_match);

static struct platform_driver sun60i_msgbox_driver = {
	.probe = sun60i_msgbox_probe,
	.driver = {
		.name = "sun60i-msgbox",
		.of_match_table = sun60i_msgbox_of_match,
	},
};
module_platform_driver(sun60i_msgbox_driver);

MODULE_DESCRIPTION("Allwinner A733 dual-bank hardware message box");
MODULE_LICENSE("GPL");
