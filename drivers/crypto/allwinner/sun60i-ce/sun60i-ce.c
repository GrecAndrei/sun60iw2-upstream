// SPDX-License-Identifier: GPL-2.0
/*
 * sun60i-ce - Allwinner A733 crypto engine
 *
 * The register interface and task descriptor are those of the "v5" engine
 * found in the shipping vendor kernel for this SoC; they are not compatible
 * with sun8i-ce. Block-aligned AES-ECB and AES-CBC are exposed through the
 * crypto API; each request runs as one single-entry task on flow 0.
 */

#include <crypto/aes.h>
#include <crypto/engine.h>
#include <crypto/internal/skcipher.h>
#include <linux/clk.h>
#include <linux/completion.h>
#include <linux/dma-mapping.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/reset.h>
#include <crypto/scatterwalk.h>
#include <linux/scatterlist.h>
#include <linux/slab.h>
#include <linux/string.h>

#define CE_TSK0			0x00
#define CE_TSK1			0x04
#define CE_ICR			0x08
#define CE_ISR			0x0c
#define CE_TLR			0x10
#define CE_TSR			0x14
#define CE_ERR			0x18
#define CE_VER			0x90

#define CE_FLOWS		4
#define CE_ISR_FLOW(f)		(0x3 << (2 * (f)))
#define CE_ICR_FLOW(f)		BIT(f)
#define CE_TLR_SYMM		BIT(0)

#define CE_COMM_INT		BIT(31)
#define CE_COMM_DIR_SHIFT	8
#define CE_METHOD_AES		0
#define CE_SYM_MODE_SHIFT	8
#define CE_MODE_ECB		0
#define CE_MODE_CBC		1
#define CE_COMM_DIR_DEC		1

#define CE_SG_PER_TASK		8
#define CE_ADDR_MASK		0xffffffffffULL

struct sun60i_ce_sg {
	u8 src[5];
	u8 dst[5];
	u8 pad[2];
	__le32 src_len;
	__le32 dst_len;
} __packed;

struct sun60i_ce_task {
	__le32 chan;
	__le32 comm_ctl;
	__le32 sym_ctl;
	__le32 asym_ctl;
	u8 key[5];
	u8 iv[5];
	u8 ctr[5];
	u8 pad;
	__le32 data_len;
	struct sun60i_ce_sg sg[CE_SG_PER_TASK];
	u8 next_sg[5];
	u8 next_task[5];
	u8 pad2[2];
	__le32 reserved[3];
} __packed;

struct sun60i_ce {
	struct device *dev;
	void __iomem *base;
	struct clk_bulk_data clks[4];
	struct reset_control *rst;
	struct completion done;
	struct sun60i_ce_task *task;
	dma_addr_t task_dma;
	struct crypto_engine *engine;
};

struct sun60i_ce_alg {
	struct skcipher_engine_alg alg;
	u32 mode;
	struct sun60i_ce *ce;
};

struct sun60i_ce_tfm_ctx {
	struct sun60i_ce *ce;
	u8 *key;
	unsigned int keylen;
};

struct sun60i_ce_req_ctx {
	bool decrypt;
};

static void sun60i_ce_addr(u8 *dst, dma_addr_t addr)
{
	u64 a = addr & CE_ADDR_MASK;

	memcpy(dst, &a, 5);	/* little endian, 40 bits */
}

static irqreturn_t sun60i_ce_irq(int irq, void *data)
{
	struct sun60i_ce *ce = data;
	u32 pending = readl(ce->base + CE_ISR);

	if (!(pending & CE_ISR_FLOW(0)))
		return IRQ_NONE;

	writel(CE_ISR_FLOW(0), ce->base + CE_ISR);
	complete(&ce->done);
	return IRQ_HANDLED;
}

static void sun60i_ce_reset(struct sun60i_ce *ce)
{
	reset_control_assert(ce->rst);
	reset_control_deassert(ce->rst);
}

/* Run the task already built in ce->task on flow 0 and wait for it. */
static int sun60i_ce_run(struct sun60i_ce *ce)
{
	u32 err;

	wmb();
	reinit_completion(&ce->done);
	writel(CE_ISR_FLOW(0), ce->base + CE_ISR);
	writel(CE_ICR_FLOW(0), ce->base + CE_ICR);
	writel(lower_32_bits(ce->task_dma), ce->base + CE_TSK0);
	writel(upper_32_bits(ce->task_dma), ce->base + CE_TSK1);
	writel(CE_TLR_SYMM, ce->base + CE_TLR);

	if (!wait_for_completion_timeout(&ce->done, HZ)) {
		dev_err(ce->dev, "timeout: ISR=%#x TSR=%#x ERR=%#x\n",
			readl(ce->base + CE_ISR), readl(ce->base + CE_TSR),
			readl(ce->base + CE_ERR));
		sun60i_ce_reset(ce);
		return -ETIMEDOUT;
	}

	err = readl(ce->base + CE_ERR);
	if (err) {
		dev_err(ce->dev, "engine error %#x\n", err);
		sun60i_ce_reset(ce);
		return -EIO;
	}
	return 0;
}

/* Map the request's scatterlists and run it; -E2BIG means "use a bounce". */
static int sun60i_ce_run_direct(struct sun60i_ce *ce, struct skcipher_request *req)
{
	struct device *dev = ce->dev;
	unsigned int len = req->cryptlen;
	int nsrc = sg_nents_for_len(req->src, len);
	int ndst = sg_nents_for_len(req->dst, len);
	bool in_place = req->src == req->dst;
	int msrc, mdst, ret;

	if (nsrc < 0 || ndst < 0)
		return -EINVAL;

	if (in_place) {
		msrc = dma_map_sg(dev, req->src, nsrc, DMA_BIDIRECTIONAL);
		mdst = msrc;
	} else {
		msrc = dma_map_sg(dev, req->src, nsrc, DMA_TO_DEVICE);
		mdst = dma_map_sg(dev, req->dst, ndst, DMA_FROM_DEVICE);
	}
	if (!msrc || !mdst) {
		ret = -EINVAL;
		goto unmap;
	}

	/*
	 * Multi-entry requests are not used: on the tested board a request split
	 * into two entries returns wrong data, with no error status, when the
	 * first entry is 16, 32, 80 or 96 bytes long. Use the direct path only
	 * when source and destination are each one contiguous segment.
	 */
	if (sg_dma_len(req->src) < len || sg_dma_len(req->dst) < len) {
		ret = -E2BIG;
		goto unmap;
	}
	sun60i_ce_addr(ce->task->sg[0].src, sg_dma_address(req->src));
	sun60i_ce_addr(ce->task->sg[0].dst, sg_dma_address(req->dst));
	ce->task->sg[0].src_len = cpu_to_le32(len);
	ce->task->sg[0].dst_len = cpu_to_le32(len);
	ret = sun60i_ce_run(ce);
unmap:
	if (in_place) {
		dma_unmap_sg(dev, req->src, nsrc, DMA_BIDIRECTIONAL);
	} else {
		dma_unmap_sg(dev, req->src, nsrc, DMA_TO_DEVICE);
		dma_unmap_sg(dev, req->dst, ndst, DMA_FROM_DEVICE);
	}
	return ret;
}

static int sun60i_ce_run_bounce(struct sun60i_ce *ce, struct skcipher_request *req)
{
	struct device *dev = ce->dev;
	struct sun60i_ce_task *t = ce->task;
	unsigned int len = req->cryptlen;
	dma_addr_t dma;
	u8 *buf;
	int ret;

	buf = kmalloc(len, GFP_KERNEL);
	if (!buf)
		return -ENOMEM;
	sg_copy_to_buffer(req->src, sg_nents_for_len(req->src, len), buf, len);
	dma = dma_map_single(dev, buf, len, DMA_BIDIRECTIONAL);
	if (dma_mapping_error(dev, dma)) {
		kfree(buf);
		return -ENOMEM;
	}
	memset(t->sg, 0, sizeof(t->sg));
	sun60i_ce_addr(t->sg[0].src, dma);
	sun60i_ce_addr(t->sg[0].dst, dma);
	t->sg[0].src_len = cpu_to_le32(len);
	t->sg[0].dst_len = cpu_to_le32(len);
	ret = sun60i_ce_run(ce);
	dma_unmap_single(dev, dma, len, DMA_BIDIRECTIONAL);
	if (!ret)
		sg_copy_from_buffer(req->dst, sg_nents_for_len(req->dst, len), buf, len);
	kfree(buf);
	return ret;
}

static int sun60i_ce_skcipher_run(struct crypto_engine *engine, void *areq)
{
	struct skcipher_request *req = container_of(areq, struct skcipher_request, base);
	struct crypto_skcipher *tfm = crypto_skcipher_reqtfm(req);
	struct sun60i_ce_tfm_ctx *op = crypto_skcipher_ctx(tfm);
	struct sun60i_ce_req_ctx *rctx = skcipher_request_ctx(req);
	struct skcipher_alg *sa = crypto_skcipher_alg(tfm);
	struct sun60i_ce_alg *alg = container_of(sa, struct sun60i_ce_alg, alg.base);
	struct sun60i_ce *ce = op->ce;
	struct device *dev = ce->dev;
	struct sun60i_ce_task *t = ce->task;
	unsigned int len = req->cryptlen;
	unsigned int ivsize = crypto_skcipher_ivsize(tfm);
	u8 *iv = NULL, nextiv[AES_BLOCK_SIZE];
	dma_addr_t key_dma, iv_dma = 0;
	int ret = 0;
	u32 keysel;

	switch (op->keylen) {
	case AES_KEYSIZE_192:
		keysel = 1;
		break;
	case AES_KEYSIZE_256:
		keysel = 2;
		break;
	default:
		keysel = 0;
		break;
	}

	key_dma = dma_map_single(dev, op->key, op->keylen, DMA_TO_DEVICE);
	if (dma_mapping_error(dev, key_dma)) {
		ret = -ENOMEM;
		goto out;
	}

	if (ivsize) {
		iv = kmemdup(req->iv, ivsize, GFP_KERNEL);
		if (!iv) {
			ret = -ENOMEM;
			goto unmap_key;
		}
		/* The chaining value handed back to the caller is the last ciphertext block. */
		if (rctx->decrypt)
			scatterwalk_map_and_copy(nextiv, req->src, len - ivsize, ivsize, 0);
		iv_dma = dma_map_single(dev, iv, ivsize, DMA_TO_DEVICE);
		if (dma_mapping_error(dev, iv_dma)) {
			ret = -ENOMEM;
			goto free_iv;
		}
	}

	memset(t, 0, sizeof(*t));
	t->comm_ctl = cpu_to_le32(CE_COMM_INT | CE_METHOD_AES |
				  ((rctx->decrypt ? CE_COMM_DIR_DEC : 0) << CE_COMM_DIR_SHIFT));
	t->sym_ctl = cpu_to_le32((alg->mode << CE_SYM_MODE_SHIFT) | keysel);
	sun60i_ce_addr(t->key, key_dma);
	if (ivsize)
		sun60i_ce_addr(t->iv, iv_dma);
	t->data_len = cpu_to_le32(len);

	ret = sun60i_ce_run_direct(ce, req);
	if (ret == -E2BIG) {
		memset(t->sg, 0, sizeof(t->sg));
		ret = sun60i_ce_run_bounce(ce, req);
	}

	if (ivsize) {
		dma_unmap_single(dev, iv_dma, ivsize, DMA_TO_DEVICE);
free_iv:
		kfree_sensitive(iv);
	}
	if (!ret && ivsize) {
		if (rctx->decrypt)
			memcpy(req->iv, nextiv, ivsize);
		else
			scatterwalk_map_and_copy(req->iv, req->dst, len - ivsize, ivsize, 0);
	}
unmap_key:
	dma_unmap_single(dev, key_dma, op->keylen, DMA_TO_DEVICE);
out:
	crypto_finalize_skcipher_request(engine, req, ret);
	return 0;
}

static int sun60i_ce_skcipher_crypt(struct skcipher_request *req, bool decrypt)
{
	struct crypto_skcipher *tfm = crypto_skcipher_reqtfm(req);
	struct sun60i_ce_tfm_ctx *op = crypto_skcipher_ctx(tfm);
	struct sun60i_ce_req_ctx *rctx = skcipher_request_ctx(req);

	if (!req->cryptlen)
		return 0;
	if (req->cryptlen % AES_BLOCK_SIZE)
		return -EINVAL;

	rctx->decrypt = decrypt;
	return crypto_transfer_skcipher_request_to_engine(op->ce->engine, req);
}

static int sun60i_ce_encrypt(struct skcipher_request *req)
{
	return sun60i_ce_skcipher_crypt(req, false);
}

static int sun60i_ce_decrypt(struct skcipher_request *req)
{
	return sun60i_ce_skcipher_crypt(req, true);
}

static int sun60i_ce_setkey(struct crypto_skcipher *tfm, const u8 *key,
			    unsigned int keylen)
{
	struct sun60i_ce_tfm_ctx *op = crypto_skcipher_ctx(tfm);

	switch (keylen) {
	case AES_KEYSIZE_128:
	case AES_KEYSIZE_192:
	case AES_KEYSIZE_256:
		break;
	default:
		return -EINVAL;
	}

	kfree_sensitive(op->key);
	op->keylen = keylen;
	op->key = kmemdup(key, keylen, GFP_KERNEL | GFP_DMA);
	if (!op->key)
		return -ENOMEM;
	return 0;
}

static int sun60i_ce_init_tfm(struct crypto_skcipher *tfm)
{
	struct sun60i_ce_tfm_ctx *op = crypto_skcipher_ctx(tfm);
	struct skcipher_alg *sa = crypto_skcipher_alg(tfm);
	struct sun60i_ce_alg *alg = container_of(sa, struct sun60i_ce_alg, alg.base);

	op->ce = alg->ce;
	crypto_skcipher_set_reqsize(tfm, sizeof(struct sun60i_ce_req_ctx));
	return 0;
}

static void sun60i_ce_exit_tfm(struct crypto_skcipher *tfm)
{
	struct sun60i_ce_tfm_ctx *op = crypto_skcipher_ctx(tfm);

	kfree_sensitive(op->key);
}

#define SUN60I_CE_ALG(_name, _driver, _mode, _ivsize) {				\
	.alg.base = {								\
		.base = {							\
			.cra_name = _name,					\
			.cra_driver_name = _driver,				\
			.cra_priority = 300,					\
			.cra_flags = CRYPTO_ALG_ASYNC |				\
				     CRYPTO_ALG_ALLOCATES_MEMORY,		\
			.cra_blocksize = AES_BLOCK_SIZE,			\
			.cra_ctxsize = sizeof(struct sun60i_ce_tfm_ctx),	\
			.cra_module = THIS_MODULE,				\
		},								\
		.min_keysize = AES_MIN_KEY_SIZE,				\
		.max_keysize = AES_MAX_KEY_SIZE,				\
		.ivsize = _ivsize,						\
		.setkey = sun60i_ce_setkey,					\
		.encrypt = sun60i_ce_encrypt,					\
		.decrypt = sun60i_ce_decrypt,					\
		.init = sun60i_ce_init_tfm,					\
		.exit = sun60i_ce_exit_tfm,					\
	},									\
	.alg.op.do_one_request = sun60i_ce_skcipher_run,			\
	.mode = _mode,								\
}

static struct sun60i_ce_alg sun60i_ce_algs[] = {
	SUN60I_CE_ALG("ecb(aes)", "ecb-aes-sun60i-ce", CE_MODE_ECB, 0),
	SUN60I_CE_ALG("cbc(aes)", "cbc-aes-sun60i-ce", CE_MODE_CBC, AES_BLOCK_SIZE),
};

static int sun60i_ce_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct sun60i_ce *ce;
	int irq, ret, i, registered = 0;

	ce = devm_kzalloc(dev, sizeof(*ce), GFP_KERNEL);
	if (!ce)
		return -ENOMEM;
	ce->dev = dev;
	platform_set_drvdata(pdev, ce);

	ce->base = devm_platform_ioremap_resource_byname(pdev, "ns");
	if (IS_ERR(ce->base))
		return PTR_ERR(ce->base);

	ce->clks[0].id = "bus";
	ce->clks[1].id = "mod";
	ce->clks[2].id = "ram";
	ce->clks[3].id = "sys";
	ret = devm_clk_bulk_get(dev, ARRAY_SIZE(ce->clks), ce->clks);
	if (ret)
		return dev_err_probe(dev, ret, "failed to get clocks\n");

	ce->rst = devm_reset_control_get_exclusive(dev, NULL);
	if (IS_ERR(ce->rst))
		return dev_err_probe(dev, PTR_ERR(ce->rst), "no reset\n");

	ret = dma_set_mask_and_coherent(dev, DMA_BIT_MASK(40));
	if (ret)
		return ret;

	init_completion(&ce->done);
	ce->task = dmam_alloc_coherent(dev, sizeof(*ce->task), &ce->task_dma,
				       GFP_KERNEL);
	if (!ce->task)
		return -ENOMEM;

	irq = platform_get_irq_byname(pdev, "ns");
	if (irq < 0)
		return irq;
	ret = devm_request_irq(dev, irq, sun60i_ce_irq, 0, dev_name(dev), ce);
	if (ret)
		return ret;

	ret = reset_control_deassert(ce->rst);
	if (ret)
		return ret;
	ret = clk_bulk_prepare_enable(ARRAY_SIZE(ce->clks), ce->clks);
	if (ret) {
		reset_control_assert(ce->rst);
		return ret;
	}

	dev_info(dev, "A733 crypto engine, version %#x, module clock %lu Hz\n",
		 readl(ce->base + CE_VER), clk_get_rate(ce->clks[1].clk));

	ce->engine = crypto_engine_alloc_init(dev, true);
	if (!ce->engine) {
		ret = -ENOMEM;
		goto err_clk;
	}
	ret = crypto_engine_start(ce->engine);
	if (ret)
		goto err_engine;

	for (i = 0; i < ARRAY_SIZE(sun60i_ce_algs); i++) {
		sun60i_ce_algs[i].ce = ce;
		ret = crypto_engine_register_skcipher(&sun60i_ce_algs[i].alg);
		if (ret) {
			dev_err(dev, "failed to register %s: %d\n",
				sun60i_ce_algs[i].alg.base.base.cra_name, ret);
			goto err_algs;
		}
		registered++;
	}
	return 0;

err_algs:
	while (registered--)
		crypto_engine_unregister_skcipher(&sun60i_ce_algs[registered].alg);
err_engine:
	crypto_engine_exit(ce->engine);
err_clk:
	clk_bulk_disable_unprepare(ARRAY_SIZE(ce->clks), ce->clks);
	reset_control_assert(ce->rst);
	return ret;
}

static void sun60i_ce_remove(struct platform_device *pdev)
{
	struct sun60i_ce *ce = platform_get_drvdata(pdev);
	int i;

	for (i = 0; i < ARRAY_SIZE(sun60i_ce_algs); i++)
		crypto_engine_unregister_skcipher(&sun60i_ce_algs[i].alg);
	crypto_engine_exit(ce->engine);
	clk_bulk_disable_unprepare(ARRAY_SIZE(ce->clks), ce->clks);
	reset_control_assert(ce->rst);
}

static const struct of_device_id sun60i_ce_of_match[] = {
	{ .compatible = "allwinner,sun60i-a733-crypto" },
	{ }
};
MODULE_DEVICE_TABLE(of, sun60i_ce_of_match);

static struct platform_driver sun60i_ce_driver = {
	.probe = sun60i_ce_probe,
	.remove = sun60i_ce_remove,
	.driver = {
		.name = "sun60i-ce",
		.of_match_table = sun60i_ce_of_match,
	},
};
module_platform_driver(sun60i_ce_driver);

MODULE_DESCRIPTION("Allwinner A733 crypto engine driver");
MODULE_LICENSE("GPL");
