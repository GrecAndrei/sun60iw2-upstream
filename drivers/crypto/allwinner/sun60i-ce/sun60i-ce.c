// SPDX-License-Identifier: GPL-2.0
/*
 * sun60i-ce - Allwinner A733 crypto engine
 *
 * The register interface and task descriptor are those of the "v5" engine
 * found in the shipping vendor kernel for this SoC; they are not compatible
 * with sun8i-ce. Block-aligned AES-ECB and AES-CBC and the MD5/SHA-1/SHA-2
 * hashes are exposed through the crypto API; each request runs as single-entry
 * tasks on flow 0.
 */

#include <crypto/aes.h>
#include <crypto/engine.h>
#include <crypto/des.h>
#include <crypto/gcm.h>
#include <crypto/internal/aead.h>
#include <crypto/internal/des.h>
#include <crypto/internal/hash.h>
#include <crypto/internal/skcipher.h>
#include <crypto/sm4.h>
#include <crypto/xts.h>
#include <crypto/md5.h>
#include <crypto/sha1.h>
#include <crypto/sha2.h>
#include <linux/cleanup.h>
#include <linux/clk.h>
#include <linux/completion.h>
#include <linux/dma-mapping.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/hw_random.h>
#include <linux/module.h>
#include <linux/unaligned.h>
#include <linux/mutex.h>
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
#define CE_TLR_HASH		BIT(10)
#define CE_TLR_RAES		BIT(15)

#define CE_HASH_IV_IN		BIT(8)
#define CE_HASH_LAST		BIT(12)
#define CE_HASH_XBUF		SZ_32K
#define CE_HASH_SCR_IN		CE_HASH_XBUF
#define CE_HASH_SCR_OUT		(CE_HASH_XBUF + 128)
#define CE_HASH_SCR_SIZE	(CE_HASH_XBUF + 256)

#define CE_COMM_INT		BIT(31)
#define CE_COMM_DIR_SHIFT	8
#define CE_METHOD_AES		0
#define CE_METHOD_DES		1
#define CE_METHOD_3DES		2
#define CE_METHOD_SM4		3
#define CE_METHOD_RAES		0x30	/* XTS runs on a separate AES unit */
#define CE_SYM_MODE_SHIFT	8
#define CE_MODE_ECB		0
#define CE_MODE_CBC		1
#define CE_MODE_CTR		2
#define CE_MODE_GCM		8
#define CE_MODE_XTS		9
#define CE_SYM_XTS_FIRST	BIT(12)
#define CE_SYM_XTS_LAST		BIT(13)
#define CE_SYM_CTR_SIZE_SHIFT	2
#define CE_CTR_SIZE_128		3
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

/* Hash and RNG tasks use a different descriptor from the cipher tasks. */
struct sun60i_ce_htask {
	__le32 comm_ctl;
	__le32 main_cmd;
	u8 data_len[5];
	u8 key[5];
	u8 iv[5];
	u8 pad;
	struct sun60i_ce_sg sg[CE_SG_PER_TASK];
	u8 next_sg[5];
	u8 next_task[5];
	u8 pad2[2];
	__le32 reserved[3];
} __packed;

struct sun60i_ce {
	struct device *dev;
	void __iomem *base;
	struct clk_bulk_data clks[6];
	struct reset_control *rst;
	struct completion done;
	struct sun60i_ce_task *task;
	dma_addr_t task_dma;
	struct crypto_engine *engine;
	u8 *xbuf;
	dma_addr_t xbuf_dma;
	struct mutex lock;	/* the single task buffer and flow */
	bool suspended;		/* system sleep: interrupts may be off */
	struct hwrng rng;
	char rng_name[32];
};

struct sun60i_ce_alg {
	struct skcipher_engine_alg alg;
	u32 mode;
	u32 method;
	struct sun60i_ce *ce;
};

struct sun60i_ce_tfm_ctx {
	struct sun60i_ce *ce;
	u8 *key;
	unsigned int keylen;
	struct crypto_skcipher *fallback;
};

struct sun60i_ce_req_ctx {
	bool decrypt;
	struct skcipher_request fbreq;	/* keep at the end */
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
static int sun60i_ce_run(struct sun60i_ce *ce, u32 tlr)
{
	u32 err;

	lockdep_assert_held(&ce->lock);

	/*
	 * The hwrng fill thread is not frozen for system sleep, and the
	 * completion interrupt is disabled once devices are suspended.
	 */
	if (ce->suspended)
		return -EBUSY;

	wmb();
	reinit_completion(&ce->done);
	writel(CE_ISR_FLOW(0), ce->base + CE_ISR);
	writel(CE_ICR_FLOW(0), ce->base + CE_ICR);
	writel(lower_32_bits(ce->task_dma), ce->base + CE_TSK0);
	writel(upper_32_bits(ce->task_dma), ce->base + CE_TSK1);
	writel(tlr, ce->base + CE_TLR);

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
	ret = sun60i_ce_run(ce, CE_TLR_SYMM);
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
	ret = sun60i_ce_run(ce, CE_TLR_SYMM);
	dma_unmap_single(dev, dma, len, DMA_BIDIRECTIONAL);
	if (!ret)
		sg_copy_from_buffer(req->dst, sg_nents_for_len(req->dst, len), buf, len);
	kfree(buf);
	return ret;
}

static int sun60i_ce_skcipher_do(struct crypto_engine *engine, void *areq)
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

	if (alg->method != CE_METHOD_AES)
		keysel = 0;
	else if (op->keylen == AES_KEYSIZE_192)
		keysel = 1;
	else if (op->keylen == AES_KEYSIZE_256)
		keysel = 2;
	else
		keysel = 0;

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
	t->comm_ctl = cpu_to_le32(CE_COMM_INT | alg->method |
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
	if (req->cryptlen % crypto_skcipher_blocksize(tfm))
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

static int sun60i_ce_des_setkey(struct crypto_skcipher *tfm, const u8 *key,
				unsigned int keylen)
{
	struct sun60i_ce_tfm_ctx *op = crypto_skcipher_ctx(tfm);
	int ret = verify_skcipher_des_key(tfm, key);

	if (ret)
		return ret;
	kfree_sensitive(op->key);
	op->keylen = keylen;
	op->key = kmemdup(key, keylen, GFP_KERNEL | GFP_DMA);
	return op->key ? 0 : -ENOMEM;
}

static int sun60i_ce_des3_setkey(struct crypto_skcipher *tfm, const u8 *key,
				 unsigned int keylen)
{
	struct sun60i_ce_tfm_ctx *op = crypto_skcipher_ctx(tfm);
	int ret = verify_skcipher_des3_key(tfm, key);

	if (ret)
		return ret;
	kfree_sensitive(op->key);
	op->keylen = keylen;
	op->key = kmemdup(key, keylen, GFP_KERNEL | GFP_DMA);
	return op->key ? 0 : -ENOMEM;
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


/*
 * CTR: any length, counter is the full 128-bit big-endian block, read from
 * the task's IV address (the separate counter address was observed to be
 * ignored: the engine then used an all-zero counter). The engine
 * only takes whole blocks, so the data is staged in a zero-padded bounce
 * buffer and only the requested bytes are returned.
 */
/* Run one CTR segment of whole blocks in place in buf. */
static int sun60i_ce_ctr_seg(struct sun60i_ce *ce, struct sun60i_ce_tfm_ctx *op, bool sm4,
			     u8 *ctr, u8 *buf, unsigned int plen)
{
	struct device *dev = ce->dev;
	struct sun60i_ce_task *t = ce->task;
	u32 keysel = op->keylen == AES_KEYSIZE_256 ? 2 : op->keylen == AES_KEYSIZE_192 ? 1 : 0;
	dma_addr_t key_dma, ctr_dma, dma;
	int ret = -ENOMEM;

	key_dma = dma_map_single(dev, op->key, op->keylen, DMA_TO_DEVICE);
	if (dma_mapping_error(dev, key_dma))
		return ret;
	ctr_dma = dma_map_single(dev, ctr, AES_BLOCK_SIZE, DMA_TO_DEVICE);
	if (dma_mapping_error(dev, ctr_dma))
		goto unmap_key;
	dma = dma_map_single(dev, buf, plen, DMA_BIDIRECTIONAL);
	if (dma_mapping_error(dev, dma))
		goto unmap_ctr;

	memset(t, 0, sizeof(*t));
	t->comm_ctl = cpu_to_le32(CE_COMM_INT | (sm4 ? CE_METHOD_SM4 : CE_METHOD_AES));
	t->sym_ctl = cpu_to_le32((CE_MODE_CTR << CE_SYM_MODE_SHIFT) |
				 (CE_CTR_SIZE_128 << CE_SYM_CTR_SIZE_SHIFT) |
				 (sm4 ? 0 : keysel));
	sun60i_ce_addr(t->key, key_dma);
	sun60i_ce_addr(t->iv, ctr_dma);
	t->data_len = cpu_to_le32(plen);
	sun60i_ce_addr(t->sg[0].src, dma);
	sun60i_ce_addr(t->sg[0].dst, dma);
	t->sg[0].src_len = cpu_to_le32(plen);
	t->sg[0].dst_len = cpu_to_le32(plen);
	ret = sun60i_ce_run(ce, CE_TLR_SYMM);
	/*
	 * After an SM4 CTR operation the engine's output path stays one
	 * block out of step and every later operation returns stale data;
	 * a reset of the engine clears it.
	 */
	if (sm4 && !ret)
		sun60i_ce_reset(ce);

	dma_unmap_single(dev, dma, plen, DMA_BIDIRECTIONAL);
unmap_ctr:
	dma_unmap_single(dev, ctr_dma, AES_BLOCK_SIZE, DMA_TO_DEVICE);
unmap_key:
	dma_unmap_single(dev, key_dma, op->keylen, DMA_TO_DEVICE);
	return ret;
}

static void sun60i_ce_ctr_add(u8 *ctr, u64 n)
{
	u64 hi = get_unaligned_be64(ctr), lo = get_unaligned_be64(ctr + 8);

	lo += n;
	if (lo < n)
		hi++;
	put_unaligned_be64(hi, ctr);
	put_unaligned_be64(lo, ctr + 8);
}

static int sun60i_ce_ctr_do(struct crypto_engine *engine, struct skcipher_request *req)
{
	struct crypto_skcipher *tfm = crypto_skcipher_reqtfm(req);
	struct sun60i_ce_tfm_ctx *op = crypto_skcipher_ctx(tfm);
	struct sun60i_ce_alg *alg = container_of(crypto_skcipher_alg(tfm), struct sun60i_ce_alg, alg.base);
	bool sm4 = alg->method == CE_METHOD_SM4;
	unsigned int len = req->cryptlen, plen = round_up(len, AES_BLOCK_SIZE);
	u8 *ctr, *buf;
	int ret = -ENOMEM;

	ctr = kmemdup(req->iv, AES_BLOCK_SIZE, GFP_KERNEL);
	buf = kzalloc(plen, GFP_KERNEL);
	if (!ctr || !buf)
		goto free;
	sg_copy_to_buffer(req->src, sg_nents_for_len(req->src, len), buf, len);

	ret = sun60i_ce_ctr_seg(op->ce, op, sm4, ctr, buf, plen);
	if (!ret)
		sun60i_ce_ctr_add(ctr, plen / AES_BLOCK_SIZE);

	if (!ret) {
		sg_copy_from_buffer(req->dst, sg_nents_for_len(req->dst, len), buf, len);
		memcpy(req->iv, ctr, AES_BLOCK_SIZE);
	}
free:
	kfree_sensitive(buf);
	kfree_sensitive(ctr);
	crypto_finalize_skcipher_request(engine, req, ret);
	return 0;
}

static int sun60i_ce_xts_do(struct crypto_engine *engine, struct skcipher_request *req);

static int sun60i_ce_skcipher_run(struct crypto_engine *engine, void *areq)
{
	struct skcipher_request *req = container_of(areq, struct skcipher_request, base);
	struct crypto_skcipher *tfm = crypto_skcipher_reqtfm(req);
	struct sun60i_ce_tfm_ctx *op = crypto_skcipher_ctx(tfm);
	struct sun60i_ce_alg *alg = container_of(crypto_skcipher_alg(tfm), struct sun60i_ce_alg, alg.base);

	guard(mutex)(&op->ce->lock);
	if (alg->mode == CE_MODE_CTR)
		return sun60i_ce_ctr_do(engine, req);
	if (alg->mode == CE_MODE_XTS)
		return sun60i_ce_xts_do(engine, req);
	return sun60i_ce_skcipher_do(engine, areq);
}

#define SUN60I_CE_ALG(_name, _driver, _mode, _ivsize, _bs) {				\
	.alg.base = {								\
		.base = {							\
			.cra_name = _name,					\
			.cra_driver_name = _driver,				\
			.cra_priority = 300,					\
			.cra_flags = CRYPTO_ALG_ASYNC |				\
				     CRYPTO_ALG_ALLOCATES_MEMORY,		\
			.cra_blocksize = _bs,					\
			.cra_ctxsize = sizeof(struct sun60i_ce_tfm_ctx),	\
			.cra_module = THIS_MODULE,				\
		},								\
		.min_keysize = AES_MIN_KEY_SIZE,				\
		.max_keysize = AES_MAX_KEY_SIZE,				\
		.ivsize = _ivsize,						\
		.chunksize = AES_BLOCK_SIZE,					\
		.setkey = sun60i_ce_setkey,					\
		.encrypt = sun60i_ce_encrypt,					\
		.decrypt = sun60i_ce_decrypt,					\
		.init = sun60i_ce_init_tfm,					\
		.exit = sun60i_ce_exit_tfm,					\
	},									\
	.alg.op.do_one_request = sun60i_ce_skcipher_run,			\
	.mode = _mode,								\
}

#define SUN60I_CE_DES_ALG(_name, _driver, _mode, _ivsize, _method, _keysize, _setkey) {	\
	.alg.base = {								\
		.base = {							\
			.cra_name = _name,					\
			.cra_driver_name = _driver,				\
			.cra_priority = 300,					\
			.cra_flags = CRYPTO_ALG_ASYNC |				\
				     CRYPTO_ALG_ALLOCATES_MEMORY,		\
			.cra_blocksize = DES_BLOCK_SIZE,			\
			.cra_ctxsize = sizeof(struct sun60i_ce_tfm_ctx),	\
			.cra_module = THIS_MODULE,				\
		},								\
		.min_keysize = _keysize,					\
		.max_keysize = _keysize,					\
		.ivsize = _ivsize,						\
		.setkey = _setkey,						\
		.encrypt = sun60i_ce_encrypt,					\
		.decrypt = sun60i_ce_decrypt,					\
		.init = sun60i_ce_init_tfm,					\
		.exit = sun60i_ce_exit_tfm,					\
	},									\
	.alg.op.do_one_request = sun60i_ce_skcipher_run,			\
	.mode = _mode,								\
	.method = _method,							\
}

#define SUN60I_CE_SM4_ALG(_name, _driver, _mode, _ivsize, _bs) {			\
	.alg.base = {								\
		.base = {							\
			.cra_name = _name,					\
			.cra_driver_name = _driver,				\
			.cra_priority = 300,					\
			.cra_flags = CRYPTO_ALG_ASYNC |				\
				     CRYPTO_ALG_ALLOCATES_MEMORY,		\
			.cra_blocksize = _bs,					\
			.cra_ctxsize = sizeof(struct sun60i_ce_tfm_ctx),	\
			.cra_module = THIS_MODULE,				\
		},								\
		.min_keysize = SM4_KEY_SIZE,					\
		.max_keysize = SM4_KEY_SIZE,					\
		.ivsize = _ivsize,						\
		.chunksize = SM4_BLOCK_SIZE,					\
		.setkey = sun60i_ce_setkey,					\
		.encrypt = sun60i_ce_encrypt,					\
		.decrypt = sun60i_ce_decrypt,					\
		.init = sun60i_ce_init_tfm,					\
		.exit = sun60i_ce_exit_tfm,					\
	},									\
	.alg.op.do_one_request = sun60i_ce_skcipher_run,			\
	.mode = _mode,								\
	.method = CE_METHOD_SM4,						\
}

static struct sun60i_ce_alg sun60i_ce_algs[] = {
	SUN60I_CE_ALG("ecb(aes)", "ecb-aes-sun60i-ce", CE_MODE_ECB, 0, AES_BLOCK_SIZE),
	SUN60I_CE_ALG("cbc(aes)", "cbc-aes-sun60i-ce", CE_MODE_CBC, AES_BLOCK_SIZE, AES_BLOCK_SIZE),
	SUN60I_CE_ALG("ctr(aes)", "ctr-aes-sun60i-ce", CE_MODE_CTR, AES_BLOCK_SIZE, 1),
	SUN60I_CE_SM4_ALG("ecb(sm4)", "ecb-sm4-sun60i-ce", CE_MODE_ECB, 0, SM4_BLOCK_SIZE),
	SUN60I_CE_SM4_ALG("cbc(sm4)", "cbc-sm4-sun60i-ce", CE_MODE_CBC, SM4_BLOCK_SIZE, SM4_BLOCK_SIZE),
	SUN60I_CE_SM4_ALG("ctr(sm4)", "ctr-sm4-sun60i-ce", CE_MODE_CTR, SM4_BLOCK_SIZE, 1),
	SUN60I_CE_DES_ALG("ecb(des)", "ecb-des-sun60i-ce", CE_MODE_ECB, 0, CE_METHOD_DES,
			  DES_KEY_SIZE, sun60i_ce_des_setkey),
	SUN60I_CE_DES_ALG("cbc(des)", "cbc-des-sun60i-ce", CE_MODE_CBC, DES_BLOCK_SIZE, CE_METHOD_DES,
			  DES_KEY_SIZE, sun60i_ce_des_setkey),
	SUN60I_CE_DES_ALG("ecb(des3_ede)", "ecb-des3-sun60i-ce", CE_MODE_ECB, 0, CE_METHOD_3DES,
			  DES3_EDE_KEY_SIZE, sun60i_ce_des3_setkey),
	SUN60I_CE_DES_ALG("cbc(des3_ede)", "cbc-des3-sun60i-ce", CE_MODE_CBC, DES_BLOCK_SIZE, CE_METHOD_3DES,
			  DES3_EDE_KEY_SIZE, sun60i_ce_des3_setkey),
};


/*
 * XTS: one task per request with the whole data unit, so the tweak is the
 * request IV. The key is both AES keys back to back; the engine takes the
 * address of the first and the size of one. Lengths that are not a multiple
 * of the block size need ciphertext stealing, which is left to software.
 */
static int sun60i_ce_xts_do(struct crypto_engine *engine, struct skcipher_request *req)
{
	struct crypto_skcipher *tfm = crypto_skcipher_reqtfm(req);
	struct sun60i_ce_tfm_ctx *op = crypto_skcipher_ctx(tfm);
	struct sun60i_ce_req_ctx *rctx = skcipher_request_ctx(req);
	struct sun60i_ce *ce = op->ce;
	struct device *dev = ce->dev;
	struct sun60i_ce_task *t = ce->task;
	unsigned int len = req->cryptlen;
	dma_addr_t key_dma, iv_dma, dma;
	u8 *iv, *buf;
	u32 keysel = op->keylen == 2 * AES_KEYSIZE_256 ? 2 : op->keylen == 2 * AES_KEYSIZE_192 ? 1 : 0;
	int ret = -ENOMEM;

	iv = kmemdup(req->iv, AES_BLOCK_SIZE, GFP_KERNEL);
	buf = kmalloc(len, GFP_KERNEL);
	if (!iv || !buf)
		goto free;
	sg_copy_to_buffer(req->src, sg_nents_for_len(req->src, len), buf, len);

	key_dma = dma_map_single(dev, op->key, op->keylen, DMA_TO_DEVICE);
	if (dma_mapping_error(dev, key_dma))
		goto free;
	iv_dma = dma_map_single(dev, iv, AES_BLOCK_SIZE, DMA_TO_DEVICE);
	if (dma_mapping_error(dev, iv_dma))
		goto unmap_key;
	dma = dma_map_single(dev, buf, len, DMA_BIDIRECTIONAL);
	if (dma_mapping_error(dev, dma))
		goto unmap_iv;

	memset(t, 0, sizeof(*t));
	t->comm_ctl = cpu_to_le32(CE_COMM_INT | CE_METHOD_RAES |
				  ((rctx->decrypt ? CE_COMM_DIR_DEC : 0) << CE_COMM_DIR_SHIFT));
	t->sym_ctl = cpu_to_le32((CE_MODE_XTS << CE_SYM_MODE_SHIFT) | CE_SYM_XTS_FIRST |
				 CE_SYM_XTS_LAST | keysel);
	sun60i_ce_addr(t->key, key_dma);
	sun60i_ce_addr(t->iv, iv_dma);
	t->data_len = cpu_to_le32(len);
	sun60i_ce_addr(t->sg[0].src, dma);
	sun60i_ce_addr(t->sg[0].dst, dma);
	t->sg[0].src_len = cpu_to_le32(len);
	t->sg[0].dst_len = cpu_to_le32(len);
	ret = sun60i_ce_run(ce, CE_TLR_RAES);

	dma_unmap_single(dev, dma, len, DMA_BIDIRECTIONAL);
	if (!ret)
		sg_copy_from_buffer(req->dst, sg_nents_for_len(req->dst, len), buf, len);
unmap_iv:
	dma_unmap_single(dev, iv_dma, AES_BLOCK_SIZE, DMA_TO_DEVICE);
unmap_key:
	dma_unmap_single(dev, key_dma, op->keylen, DMA_TO_DEVICE);
free:
	kfree_sensitive(buf);
	kfree_sensitive(iv);
	crypto_finalize_skcipher_request(engine, req, ret);
	return 0;
}

static int sun60i_ce_xts_crypt(struct skcipher_request *req, bool decrypt)
{
	struct crypto_skcipher *tfm = crypto_skcipher_reqtfm(req);
	struct sun60i_ce_tfm_ctx *op = crypto_skcipher_ctx(tfm);
	struct sun60i_ce_req_ctx *rctx = skcipher_request_ctx(req);

	if (req->cryptlen < AES_BLOCK_SIZE)
		return -EINVAL;
	if (req->cryptlen % AES_BLOCK_SIZE) {
		skcipher_request_set_tfm(&rctx->fbreq, op->fallback);
		skcipher_request_set_callback(&rctx->fbreq, req->base.flags, req->base.complete,
					      req->base.data);
		skcipher_request_set_crypt(&rctx->fbreq, req->src, req->dst, req->cryptlen, req->iv);
		return decrypt ? crypto_skcipher_decrypt(&rctx->fbreq) :
				 crypto_skcipher_encrypt(&rctx->fbreq);
	}
	rctx->decrypt = decrypt;
	return crypto_transfer_skcipher_request_to_engine(op->ce->engine, req);
}

static int sun60i_ce_xts_encrypt(struct skcipher_request *req)
{
	return sun60i_ce_xts_crypt(req, false);
}

static int sun60i_ce_xts_decrypt(struct skcipher_request *req)
{
	return sun60i_ce_xts_crypt(req, true);
}

static int sun60i_ce_xts_setkey(struct crypto_skcipher *tfm, const u8 *key, unsigned int keylen)
{
	struct sun60i_ce_tfm_ctx *op = crypto_skcipher_ctx(tfm);
	int ret;

	if (keylen != 2 * AES_KEYSIZE_128 && keylen != 2 * AES_KEYSIZE_192 &&
	    keylen != 2 * AES_KEYSIZE_256)
		return -EINVAL;
	ret = xts_verify_key(tfm, key, keylen);
	if (ret)
		return ret;
	crypto_skcipher_clear_flags(op->fallback, CRYPTO_TFM_REQ_MASK);
	crypto_skcipher_set_flags(op->fallback, crypto_skcipher_get_flags(tfm) & CRYPTO_TFM_REQ_MASK);
	ret = crypto_skcipher_setkey(op->fallback, key, keylen);
	if (ret)
		return ret;
	kfree_sensitive(op->key);
	op->keylen = keylen;
	op->key = kmemdup(key, keylen, GFP_KERNEL | GFP_DMA);
	return op->key ? 0 : -ENOMEM;
}

static int sun60i_ce_xts_init_tfm(struct crypto_skcipher *tfm)
{
	struct sun60i_ce_tfm_ctx *op = crypto_skcipher_ctx(tfm);
	struct sun60i_ce_alg *alg = container_of(crypto_skcipher_alg(tfm), struct sun60i_ce_alg, alg.base);
	const char *name = crypto_tfm_alg_name(crypto_skcipher_tfm(tfm));

	op->ce = alg->ce;
	op->fallback = crypto_alloc_skcipher(name, 0, CRYPTO_ALG_NEED_FALLBACK);
	if (IS_ERR(op->fallback))
		return PTR_ERR(op->fallback);
	crypto_skcipher_set_reqsize(tfm, sizeof(struct sun60i_ce_req_ctx) +
				    crypto_skcipher_reqsize(op->fallback));
	return 0;
}

static void sun60i_ce_xts_exit_tfm(struct crypto_skcipher *tfm)
{
	struct sun60i_ce_tfm_ctx *op = crypto_skcipher_ctx(tfm);

	kfree_sensitive(op->key);
	crypto_free_skcipher(op->fallback);
}

static struct sun60i_ce_alg sun60i_ce_xts = {
	.alg.base = {
		.base = {
			.cra_name = "xts(aes)",
			.cra_driver_name = "xts-aes-sun60i-ce",
			.cra_priority = 300,
			.cra_flags = CRYPTO_ALG_ASYNC | CRYPTO_ALG_ALLOCATES_MEMORY | CRYPTO_ALG_NEED_FALLBACK,
			.cra_blocksize = AES_BLOCK_SIZE,
			.cra_ctxsize = sizeof(struct sun60i_ce_tfm_ctx),
			.cra_module = THIS_MODULE,
		},
		.min_keysize = 2 * AES_KEYSIZE_128,
		.max_keysize = 2 * AES_KEYSIZE_256,
		.ivsize = AES_BLOCK_SIZE,
		.setkey = sun60i_ce_xts_setkey,
		.encrypt = sun60i_ce_xts_encrypt,
		.decrypt = sun60i_ce_xts_decrypt,
		.init = sun60i_ce_xts_init_tfm,
		.exit = sun60i_ce_xts_exit_tfm,
	},
	.alg.op.do_one_request = sun60i_ce_skcipher_run,
	.mode = CE_MODE_XTS,
};

/* ---- GCM ---- */

/*
 * GCM, as observed on this engine (the vendor tree is only a starting point):
 * the source is one packed stream of IV (12 bytes) || AAD || text, the
 * destination takes exactly the text, and the tag goes to the counter
 * address. If the destination is longer than the text the engine writes the
 * tag there too but never signals completion. On decryption the engine checks
 * the expected tag, given in the IV area, and writes 1 (match) or 0 to the
 * first word at the counter address.
 */
#define CE_COMM_GCM_TAGLEN_SHIFT	17
#define CE_SYM_GCM_CTR_WIDTH		BIT(2)
#define CE_SYM_GCM_IV_96		(1 << 4)
#define CE_SYM_LAST			BIT(16)
#define CE_GCM_IVAREA			88
#define CE_GCM_IVAREA_TAG		48
#define CE_GCM_IVAREA_IVBITS		64
#define CE_GCM_IVAREA_AADBITS		72
#define CE_GCM_IVAREA_TEXTBITS		80
#define CE_GCM_CTRAREA			48
#define CE_GCM_MAX			SZ_1M	/* larger requests use the fallback */

struct sun60i_ce_aead_ctx {
	struct sun60i_ce *ce;
	u8 *key;
	unsigned int keylen;
	struct crypto_aead *fallback;
};

struct sun60i_ce_aead_rctx {
	bool decrypt;
	struct aead_request fbreq;	/* keep at the end */
};

struct sun60i_ce_aead_alg {
	struct aead_engine_alg alg;
	struct sun60i_ce *ce;
};


static int sun60i_ce_gcm_do(struct crypto_engine *engine, struct aead_request *req)
{
	struct crypto_aead *tfm = crypto_aead_reqtfm(req);
	struct sun60i_ce_aead_ctx *op = crypto_aead_ctx(tfm);
	struct sun60i_ce_aead_rctx *rctx = aead_request_ctx(req);
	unsigned int authsize = crypto_aead_authsize(tfm);
	unsigned int textlen = req->cryptlen - (rctx->decrypt ? authsize : 0);
	/*
	 * The engine reads the text from the word after the zero-padded AAD:
	 * a text that starts mid-word times out or gives a wrong tag.  The
	 * exact lengths travel in the bit counts, so the padding is not hashed.
	 */
	unsigned int aadpad = round_up(req->assoclen, 4);
	unsigned int inlen = GCM_AES_IV_SIZE + aadpad + textlen;
	/* the source length is a whole number of words, the destination is exact */
	unsigned int inpad = round_up(inlen, 4), outpad = textlen;
	struct sun60i_ce *ce = op->ce;
	struct device *dev = ce->dev;
	struct sun60i_ce_task *t = ce->task;
	dma_addr_t in_dma, out_dma = 0, key_dma, iv_dma, ctr_dma;
	u32 keysel = op->keylen == AES_KEYSIZE_256 ? 2 : op->keylen == AES_KEYSIZE_192 ? 1 : 0;
	u8 *in, *out = NULL, *ivarea, *ctrarea;
	int ret = -ENOMEM;

	in = kzalloc(inpad, GFP_KERNEL);
	ivarea = kzalloc(CE_GCM_IVAREA, GFP_KERNEL);
	ctrarea = kzalloc(CE_GCM_CTRAREA, GFP_KERNEL);
	if (textlen)
		out = kmalloc(outpad, GFP_KERNEL);
	if (!in || !ivarea || !ctrarea || (textlen && !out))
		goto free;

	memcpy(in, req->iv, GCM_AES_IV_SIZE);
	sg_pcopy_to_buffer(req->src, sg_nents(req->src), in + GCM_AES_IV_SIZE,
			   req->assoclen, 0);
	sg_pcopy_to_buffer(req->src, sg_nents(req->src), in + GCM_AES_IV_SIZE + aadpad,
			   textlen, req->assoclen);
	if (rctx->decrypt)
		sg_pcopy_to_buffer(req->src, sg_nents(req->src),
				   ivarea + CE_GCM_IVAREA_TAG, authsize,
				   req->assoclen + textlen);
	put_unaligned_le32(GCM_AES_IV_SIZE * 8, ivarea + CE_GCM_IVAREA_IVBITS);
	put_unaligned_le32(req->assoclen * 8, ivarea + CE_GCM_IVAREA_AADBITS);
	put_unaligned_le32(textlen * 8, ivarea + CE_GCM_IVAREA_TEXTBITS);

	ret = -ENOMEM;
	in_dma = dma_map_single(dev, in, inpad, DMA_TO_DEVICE);
	if (dma_mapping_error(dev, in_dma))
		goto free;
	key_dma = dma_map_single(dev, op->key, op->keylen, DMA_TO_DEVICE);
	if (dma_mapping_error(dev, key_dma))
		goto unmap_in;
	iv_dma = dma_map_single(dev, ivarea, CE_GCM_IVAREA, DMA_TO_DEVICE);
	if (dma_mapping_error(dev, iv_dma))
		goto unmap_key;
	ctr_dma = dma_map_single(dev, ctrarea, CE_GCM_CTRAREA, DMA_BIDIRECTIONAL);
	if (dma_mapping_error(dev, ctr_dma))
		goto unmap_iv;
	if (textlen) {
		out_dma = dma_map_single(dev, out, outpad, DMA_FROM_DEVICE);
		if (dma_mapping_error(dev, out_dma))
			goto unmap_ctr;
	}

	memset(t, 0, sizeof(*t));
	t->comm_ctl = cpu_to_le32(CE_COMM_INT | CE_METHOD_AES |
				  ((rctx->decrypt ? CE_COMM_DIR_DEC : 0) << CE_COMM_DIR_SHIFT) |
				  ((authsize * 8) << CE_COMM_GCM_TAGLEN_SHIFT));
	t->sym_ctl = cpu_to_le32((CE_MODE_GCM << CE_SYM_MODE_SHIFT) | CE_SYM_GCM_CTR_WIDTH |
				 CE_SYM_GCM_IV_96 | CE_SYM_LAST | keysel);
	sun60i_ce_addr(t->key, key_dma);
	sun60i_ce_addr(t->iv, iv_dma);
	sun60i_ce_addr(t->ctr, ctr_dma);
	t->reserved[0] = cpu_to_le32(GCM_AES_IV_SIZE * 8);
	t->reserved[1] = cpu_to_le32(req->assoclen * 8);
	t->reserved[2] = cpu_to_le32(textlen * 8);
	sun60i_ce_addr(t->sg[0].src, in_dma);
	t->sg[0].src_len = cpu_to_le32(inpad);
	if (textlen) {
		sun60i_ce_addr(t->sg[0].dst, out_dma);
		t->sg[0].dst_len = cpu_to_le32(outpad);
	}
	t->data_len = cpu_to_le32(inlen + AES_BLOCK_SIZE);
	ret = sun60i_ce_run(ce, CE_TLR_SYMM);

	if (textlen)
		dma_unmap_single(dev, out_dma, outpad, DMA_FROM_DEVICE);
unmap_ctr:
	dma_unmap_single(dev, ctr_dma, CE_GCM_CTRAREA, DMA_BIDIRECTIONAL);
unmap_iv:
	dma_unmap_single(dev, iv_dma, CE_GCM_IVAREA, DMA_TO_DEVICE);
unmap_key:
	dma_unmap_single(dev, key_dma, op->keylen, DMA_TO_DEVICE);
unmap_in:
	dma_unmap_single(dev, in_dma, inpad, DMA_TO_DEVICE);

	if (!ret && rctx->decrypt && get_unaligned_le32(ctrarea) != 1)
		ret = -EBADMSG;
	if (!ret) {
		if (textlen)
			sg_pcopy_from_buffer(req->dst, sg_nents(req->dst), out, textlen,
					     req->assoclen);
		if (!rctx->decrypt)
			sg_pcopy_from_buffer(req->dst, sg_nents(req->dst), ctrarea, authsize,
					     req->assoclen + textlen);
	}
free:
	kfree_sensitive(in);
	kfree_sensitive(out);
	kfree_sensitive(ivarea);
	kfree_sensitive(ctrarea);
	crypto_finalize_aead_request(engine, req, ret);
	return 0;
}

static int sun60i_ce_gcm_run(struct crypto_engine *engine, void *areq)
{
	struct aead_request *req = container_of(areq, struct aead_request, base);
	struct sun60i_ce_aead_ctx *op = crypto_aead_ctx(crypto_aead_reqtfm(req));

	guard(mutex)(&op->ce->lock);
	return sun60i_ce_gcm_do(engine, req);
}

static int sun60i_ce_gcm_crypt(struct aead_request *req, bool decrypt)
{
	struct crypto_aead *tfm = crypto_aead_reqtfm(req);
	struct sun60i_ce_aead_ctx *op = crypto_aead_ctx(tfm);
	struct sun60i_ce_aead_rctx *rctx = aead_request_ctx(req);

	if (decrypt && req->cryptlen < crypto_aead_authsize(tfm))
		return -EINVAL;
	if (GCM_AES_IV_SIZE + round_up(req->assoclen, 4) + req->cryptlen + 4 > CE_GCM_MAX) {
		aead_request_set_tfm(&rctx->fbreq, op->fallback);
		aead_request_set_callback(&rctx->fbreq, req->base.flags, req->base.complete,
					  req->base.data);
		aead_request_set_crypt(&rctx->fbreq, req->src, req->dst, req->cryptlen, req->iv);
		aead_request_set_ad(&rctx->fbreq, req->assoclen);
		return decrypt ? crypto_aead_decrypt(&rctx->fbreq) :
				 crypto_aead_encrypt(&rctx->fbreq);
	}
	rctx->decrypt = decrypt;
	return crypto_transfer_aead_request_to_engine(op->ce->engine, req);
}

static int sun60i_ce_gcm_encrypt(struct aead_request *req)
{
	return sun60i_ce_gcm_crypt(req, false);
}

static int sun60i_ce_gcm_decrypt(struct aead_request *req)
{
	return sun60i_ce_gcm_crypt(req, true);
}

static int sun60i_ce_gcm_setkey(struct crypto_aead *tfm, const u8 *key, unsigned int keylen)
{
	struct sun60i_ce_aead_ctx *op = crypto_aead_ctx(tfm);
	int ret;

	switch (keylen) {
	case AES_KEYSIZE_128:
	case AES_KEYSIZE_192:
	case AES_KEYSIZE_256:
		break;
	default:
		return -EINVAL;
	}
	ret = crypto_aead_setkey(op->fallback, key, keylen);
	if (ret)
		return ret;
	kfree_sensitive(op->key);
	op->keylen = keylen;
	op->key = kmemdup(key, keylen, GFP_KERNEL | GFP_DMA);
	return op->key ? 0 : -ENOMEM;
}

static int sun60i_ce_gcm_setauthsize(struct crypto_aead *tfm, unsigned int authsize)
{
	struct sun60i_ce_aead_ctx *op = crypto_aead_ctx(tfm);
	int ret = crypto_gcm_check_authsize(authsize);

	return ret ?: crypto_aead_setauthsize(op->fallback, authsize);
}

static int sun60i_ce_gcm_init_tfm(struct crypto_aead *tfm)
{
	struct sun60i_ce_aead_ctx *op = crypto_aead_ctx(tfm);
	struct aead_alg *aa = crypto_aead_alg(tfm);
	struct sun60i_ce_aead_alg *alg = container_of(aa, struct sun60i_ce_aead_alg, alg.base);

	op->ce = alg->ce;
	op->fallback = crypto_alloc_aead("gcm(aes)", 0, CRYPTO_ALG_NEED_FALLBACK);
	if (IS_ERR(op->fallback))
		return PTR_ERR(op->fallback);
	crypto_aead_set_reqsize(tfm, sizeof(struct sun60i_ce_aead_rctx) +
				crypto_aead_reqsize(op->fallback));
	return 0;
}

static void sun60i_ce_gcm_exit_tfm(struct crypto_aead *tfm)
{
	struct sun60i_ce_aead_ctx *op = crypto_aead_ctx(tfm);

	kfree_sensitive(op->key);
	crypto_free_aead(op->fallback);
}

static struct sun60i_ce_aead_alg sun60i_ce_gcm = {
	.alg.base = {
		.base = {
			.cra_name = "gcm(aes)",
			.cra_driver_name = "gcm-aes-sun60i-ce",
			.cra_priority = 300,
			.cra_flags = CRYPTO_ALG_ASYNC | CRYPTO_ALG_ALLOCATES_MEMORY |
				     CRYPTO_ALG_NEED_FALLBACK,
			.cra_blocksize = 1,
			.cra_ctxsize = sizeof(struct sun60i_ce_aead_ctx),
			.cra_module = THIS_MODULE,
		},
		.ivsize = GCM_AES_IV_SIZE,
		.maxauthsize = AES_BLOCK_SIZE,
		.chunksize = AES_BLOCK_SIZE,
		.setkey = sun60i_ce_gcm_setkey,
		.setauthsize = sun60i_ce_gcm_setauthsize,
		.encrypt = sun60i_ce_gcm_encrypt,
		.decrypt = sun60i_ce_gcm_decrypt,
		.init = sun60i_ce_gcm_init_tfm,
		.exit = sun60i_ce_gcm_exit_tfm,
	},
	.alg.op.do_one_request = sun60i_ce_gcm_run,
};

/* ---- hashes ---- */

/*
 * Layout of the software library context (md5_ctx, sha1_ctx, __sha256_ctx,
 * __sha512_ctx). export/import use the same format as the software shash so
 * that the state can move to and from the fallback and the hmac template.
 */
struct sun60i_ce_hash_layout {
	u16 ctxsize;
	u16 count_off;
	u16 buf_off;
	u8 wordsize;
	bool be;	/* engine chaining state holds big-endian words */
};

#define SUN60I_CE_LAYOUT(_ctx, _count, _ws, _be) {			\
	.ctxsize = sizeof(struct _ctx),					\
	.count_off = offsetof(struct _ctx, _count),			\
	.buf_off = offsetof(struct _ctx, buf),				\
	.wordsize = _ws,						\
	.be = _be,							\
}

static const struct sun60i_ce_hash_layout sun60i_ce_md5_layout =
	SUN60I_CE_LAYOUT(md5_ctx, bytecount, 4, false);
static const struct sun60i_ce_hash_layout sun60i_ce_sha1_layout =
	SUN60I_CE_LAYOUT(sha1_ctx, bytecount, 4, true);
static const struct sun60i_ce_hash_layout sun60i_ce_sha256_layout =
	SUN60I_CE_LAYOUT(__sha256_ctx, bytecount, 4, true);
static const struct sun60i_ce_hash_layout sun60i_ce_sha512_layout =
	SUN60I_CE_LAYOUT(__sha512_ctx, bytecount_lo, 8, true);

static const u32 sun60i_ce_md5_iv[] = { MD5_H0, MD5_H1, MD5_H2, MD5_H3 };
static const u32 sun60i_ce_sha1_iv[] = { SHA1_H0, SHA1_H1, SHA1_H2, SHA1_H3, SHA1_H4 };
static const u32 sun60i_ce_sha224_iv[] = {
	SHA224_H0, SHA224_H1, SHA224_H2, SHA224_H3,
	SHA224_H4, SHA224_H5, SHA224_H6, SHA224_H7,
};
static const u32 sun60i_ce_sha256_iv[] = {
	SHA256_H0, SHA256_H1, SHA256_H2, SHA256_H3,
	SHA256_H4, SHA256_H5, SHA256_H6, SHA256_H7,
};
static const u64 sun60i_ce_sha384_iv[] = {
	SHA384_H0, SHA384_H1, SHA384_H2, SHA384_H3,
	SHA384_H4, SHA384_H5, SHA384_H6, SHA384_H7,
};
static const u64 sun60i_ce_sha512_iv[] = {
	SHA512_H0, SHA512_H1, SHA512_H2, SHA512_H3,
	SHA512_H4, SHA512_H5, SHA512_H6, SHA512_H7,
};

struct sun60i_ce_hash_alg {
	struct ahash_engine_alg alg;
	u32 method;
	u32 blksize;
	u32 statesize;	/* chaining state written by a non-final packet */
	u32 digestsize;
	const struct sun60i_ce_hash_layout *layout;
	const void *iv;	/* initial words, in the library's word size */
	struct sun60i_ce *ce;
};

struct sun60i_ce_hash_state {
	u8 state[64];
	u8 buf[SHA512_BLOCK_SIZE];
	u32 buflen;
	u64 total;		/* bytes already folded into @state */
	bool have_state;
};

struct sun60i_ce_hash_rctx {
	struct sun60i_ce_hash_state st;
	unsigned int len;	/* new bytes carried by this request */
	bool final;
};

static struct sun60i_ce_hash_alg *sun60i_ce_hash_alg_of(struct crypto_ahash *tfm)
{
	struct ahash_alg *a = crypto_ahash_alg(tfm);
	struct ahash_engine_alg *ea = container_of(a, struct ahash_engine_alg, base);

	return container_of(ea, struct sun60i_ce_hash_alg, alg);
}

/*
 * One hash packet from ce->xbuf. A non-final packet takes whole blocks and
 * writes the chaining state; the final packet takes any tail (including none)
 * and the engine pads it from the total length.
 */
static int sun60i_ce_hash_packet(struct sun60i_ce *ce, struct sun60i_ce_hash_alg *ha,
				 struct sun60i_ce_hash_state *st, u32 len, bool last, u8 *digest)
{
	struct sun60i_ce_htask *t = (void *)ce->task;
	u64 bits = (u64)len * 8;
	u64 total = (st->total + (last ? len : 0)) * 8;
	u32 comm = BIT(16) | (last ? CE_HASH_LAST : 0);
	int ret;

	memset(t, 0, sizeof(*t));
	if (st->have_state) {
		memcpy(ce->xbuf + CE_HASH_SCR_IN, st->state, ha->statesize);
		comm |= CE_HASH_IV_IN;
		sun60i_ce_addr(t->iv, ce->xbuf_dma + CE_HASH_SCR_IN);
	}
	t->comm_ctl = cpu_to_le32(comm);
	t->main_cmd = cpu_to_le32(ha->method);
	memcpy(t->data_len, &bits, 5);
	if (len) {
		sun60i_ce_addr(t->sg[0].src, ce->xbuf_dma);
		t->sg[0].src_len = cpu_to_le32(len);
	}
	sun60i_ce_addr(t->sg[0].dst, ce->xbuf_dma + CE_HASH_SCR_OUT);
	t->sg[0].dst_len = cpu_to_le32(last ? ha->digestsize : ha->statesize);
	t->reserved[2] = cpu_to_le32(lower_32_bits(total));
	t->reserved[1] = cpu_to_le32(upper_32_bits(total));

	ret = sun60i_ce_run(ce, CE_TLR_HASH);
	if (ret)
		return ret;

	if (last) {
		memcpy(digest, ce->xbuf + CE_HASH_SCR_OUT, ha->digestsize);
	} else {
		memcpy(st->state, ce->xbuf + CE_HASH_SCR_OUT, ha->statesize);
		st->have_state = true;
		st->total += len;
	}
	return 0;
}

static int sun60i_ce_hash_do(struct crypto_engine *engine, void *areq)
{
	struct ahash_request *req = ahash_request_cast(areq);
	struct crypto_ahash *tfm = crypto_ahash_reqtfm(req);
	struct sun60i_ce_hash_alg *ha = sun60i_ce_hash_alg_of(tfm);
	struct sun60i_ce_hash_rctx *rctx = ahash_request_ctx(req);
	struct sun60i_ce_hash_state *st = &rctx->st;
	struct sun60i_ce *ce = ha->ce;
	unsigned int remaining = rctx->len, srcoff = 0;
	int ret = 0;

	for (;;) {
		unsigned int n = st->buflen, take;
		bool more;

		memcpy(ce->xbuf, st->buf, n);
		st->buflen = 0;
		take = min(remaining, CE_HASH_XBUF - n);
		if (take)
			sg_pcopy_to_buffer(req->src, sg_nents(req->src),
					   ce->xbuf + n, take, srcoff);
		n += take;
		srcoff += take;
		remaining -= take;
		more = remaining > 0;

		if (rctx->final && !more) {
			ret = sun60i_ce_hash_packet(ce, ha, st, n, true,
						    req->result);
			break;
		}

		/* Whole blocks go to the engine; the rest waits for more data. */
		take = n - n % ha->blksize;
		if (take) {
			ret = sun60i_ce_hash_packet(ce, ha, st, take, false,
						    NULL);
			if (ret)
				break;
		}
		memcpy(st->buf, ce->xbuf + take, n - take);
		st->buflen = n - take;
		if (!more)
			break;
	}

	crypto_finalize_hash_request(engine, req, ret);
	return 0;
}

static int sun60i_ce_hash_run(struct crypto_engine *engine, void *areq)
{
	struct ahash_request *req = ahash_request_cast(areq);
	struct sun60i_ce_hash_alg *ha = sun60i_ce_hash_alg_of(crypto_ahash_reqtfm(req));

	guard(mutex)(&ha->ce->lock);
	return sun60i_ce_hash_do(engine, areq);
}

static int sun60i_ce_hash_queue(struct ahash_request *req, unsigned int len,
				bool final)
{
	struct crypto_ahash *tfm = crypto_ahash_reqtfm(req);
	struct sun60i_ce_hash_alg *ha = sun60i_ce_hash_alg_of(tfm);
	struct sun60i_ce_hash_rctx *rctx = ahash_request_ctx(req);

	rctx->len = len;
	rctx->final = final;
	return crypto_transfer_hash_request_to_engine(ha->ce->engine, req);
}

static int sun60i_ce_hash_init(struct ahash_request *req)
{
	struct sun60i_ce_hash_rctx *rctx = ahash_request_ctx(req);

	memset(rctx, 0, sizeof(*rctx));
	return 0;
}

static int sun60i_ce_hash_update(struct ahash_request *req)
{
	struct crypto_ahash *tfm = crypto_ahash_reqtfm(req);
	struct sun60i_ce_hash_alg *ha = sun60i_ce_hash_alg_of(tfm);
	struct sun60i_ce_hash_rctx *rctx = ahash_request_ctx(req);
	struct sun60i_ce_hash_state *st = &rctx->st;

	if (!req->nbytes)
		return 0;
	/* Short updates only fill the staging buffer. */
	if (st->buflen + req->nbytes < ha->blksize) {
		sg_pcopy_to_buffer(req->src, sg_nents(req->src),
				   st->buf + st->buflen, req->nbytes, 0);
		st->buflen += req->nbytes;
		return 0;
	}
	return sun60i_ce_hash_queue(req, req->nbytes, false);
}

static int sun60i_ce_hash_final(struct ahash_request *req)
{
	return sun60i_ce_hash_queue(req, 0, true);
}

static int sun60i_ce_hash_finup(struct ahash_request *req)
{
	return sun60i_ce_hash_queue(req, req->nbytes, true);
}

static int sun60i_ce_hash_digest(struct ahash_request *req)
{
	sun60i_ce_hash_init(req);
	return sun60i_ce_hash_finup(req);
}

/* Write the library context (state words and block-aligned byte count). */
static void sun60i_ce_hash_put(struct sun60i_ce_hash_alg *ha,
			       const struct sun60i_ce_hash_state *st, u8 *out)
{
	const struct sun60i_ce_hash_layout *l = ha->layout;
	unsigned int i, ws = l->wordsize, nw = ha->statesize / ws;
	u64 count = st->total;

	memset(out, 0, l->buf_off);
	for (i = 0; i < nw; i++) {
		const u8 *hw = st->state + i * ws;

		if (ws == 4) {
			u32 w = !st->have_state ? ((const u32 *)ha->iv)[i] :
				l->be ? get_unaligned_be32(hw) : get_unaligned_le32(hw);

			memcpy(out + i * 4, &w, 4);
		} else {
			u64 w = !st->have_state ? ((const u64 *)ha->iv)[i] :
				l->be ? get_unaligned_be64(hw) : get_unaligned_le64(hw);

			memcpy(out + i * 8, &w, 8);
		}
	}
	memcpy(out + l->count_off, &count, sizeof(count));
}

static int sun60i_ce_hash_get(struct sun60i_ce_hash_alg *ha,
			      struct sun60i_ce_hash_state *st, const u8 *in)
{
	const struct sun60i_ce_hash_layout *l = ha->layout;
	unsigned int i, ws = l->wordsize, nw = ha->statesize / ws;
	u64 count;

	memcpy(&count, in + l->count_off, sizeof(count));
	if (count % ha->blksize)
		return -EINVAL;
	if (ws == 8) {
		u64 hi;

		memcpy(&hi, in + l->count_off + 8, sizeof(hi));
		if (hi)
			return -EINVAL;
	}

	memset(st, 0, sizeof(*st));
	for (i = 0; i < nw; i++) {
		u8 *hw = st->state + i * ws;

		if (ws == 4) {
			u32 w;

			memcpy(&w, in + i * 4, 4);
			if (l->be)
				put_unaligned_be32(w, hw);
			else
				put_unaligned_le32(w, hw);
		} else {
			u64 w;

			memcpy(&w, in + i * 8, 8);
			if (l->be)
				put_unaligned_be64(w, hw);
			else
				put_unaligned_le64(w, hw);
		}
	}
	st->total = count;
	st->have_state = true;
	return 0;
}

static int sun60i_ce_hash_export(struct ahash_request *req, void *out)
{
	struct sun60i_ce_hash_alg *ha = sun60i_ce_hash_alg_of(crypto_ahash_reqtfm(req));
	struct sun60i_ce_hash_rctx *rctx = ahash_request_ctx(req);
	const struct sun60i_ce_hash_layout *l = ha->layout;
	u8 *p = out;

	sun60i_ce_hash_put(ha, &rctx->st, p);
	memset(p + l->buf_off, 0, ha->blksize);
	memcpy(p + l->buf_off, rctx->st.buf, rctx->st.buflen);
	p[l->ctxsize] = rctx->st.buflen;
	return 0;
}

static int sun60i_ce_hash_import(struct ahash_request *req, const void *in)
{
	struct sun60i_ce_hash_alg *ha = sun60i_ce_hash_alg_of(crypto_ahash_reqtfm(req));
	struct sun60i_ce_hash_rctx *rctx = ahash_request_ctx(req);
	const struct sun60i_ce_hash_layout *l = ha->layout;
	const u8 *p = in;
	u8 partial = p[l->ctxsize];
	int ret;

	if (partial >= ha->blksize)
		return -EINVAL;
	memset(rctx, 0, sizeof(*rctx));
	ret = sun60i_ce_hash_get(ha, &rctx->st, p);
	if (ret)
		return ret;
	memcpy(rctx->st.buf, p + l->buf_off, partial);
	rctx->st.buflen = partial;
	return 0;
}

static int sun60i_ce_hash_export_core(struct ahash_request *req, void *out)
{
	struct sun60i_ce_hash_alg *ha = sun60i_ce_hash_alg_of(crypto_ahash_reqtfm(req));
	struct sun60i_ce_hash_rctx *rctx = ahash_request_ctx(req);

	/* The core state has no partial block. */
	if (rctx->st.buflen)
		return -EINVAL;
	sun60i_ce_hash_put(ha, &rctx->st, out);
	return 0;
}

static int sun60i_ce_hash_import_core(struct ahash_request *req, const void *in)
{
	struct sun60i_ce_hash_alg *ha = sun60i_ce_hash_alg_of(crypto_ahash_reqtfm(req));
	struct sun60i_ce_hash_rctx *rctx = ahash_request_ctx(req);

	memset(rctx, 0, sizeof(*rctx));
	return sun60i_ce_hash_get(ha, &rctx->st, in);
}

#define SUN60I_CE_HASH(_name, _driver, _method, _blk, _state, _dig, _ctx, _layout, _iv) { \
	.alg.base = {								\
		.init = sun60i_ce_hash_init,					\
		.update = sun60i_ce_hash_update,				\
		.final = sun60i_ce_hash_final,					\
		.finup = sun60i_ce_hash_finup,					\
		.digest = sun60i_ce_hash_digest,				\
		.export = sun60i_ce_hash_export,				\
		.import = sun60i_ce_hash_import,				\
		.export_core = sun60i_ce_hash_export_core,			\
		.import_core = sun60i_ce_hash_import_core,			\
		.halg = {							\
			.digestsize = _dig,					\
			.statesize = sizeof(struct _ctx) + 1,			\
			.base = {						\
				.cra_name = _name,				\
				.cra_driver_name = _driver,			\
				.cra_priority = 300,				\
				.cra_flags = CRYPTO_ALG_ASYNC |			\
					     CRYPTO_ALG_ALLOCATES_MEMORY,	\
				.cra_blocksize = _blk,				\
				.cra_reqsize = sizeof(struct sun60i_ce_hash_rctx), \
				.cra_module = THIS_MODULE,			\
			},							\
		},								\
	},									\
	.alg.op.do_one_request = sun60i_ce_hash_run,				\
	.method = _method,							\
	.blksize = _blk,							\
	.statesize = _state,							\
	.digestsize = _dig,							\
	.layout = &(_layout),							\
	.iv = (_iv),								\
}

static struct sun60i_ce_hash_alg sun60i_ce_hashes[] = {
	SUN60I_CE_HASH("md5", "md5-sun60i-ce", 0, MD5_HMAC_BLOCK_SIZE, 16, MD5_DIGEST_SIZE,
		       md5_ctx, sun60i_ce_md5_layout, sun60i_ce_md5_iv),
	SUN60I_CE_HASH("sha1", "sha1-sun60i-ce", 1, SHA1_BLOCK_SIZE, 20, SHA1_DIGEST_SIZE,
		       sha1_ctx, sun60i_ce_sha1_layout, sun60i_ce_sha1_iv),
	SUN60I_CE_HASH("sha224", "sha224-sun60i-ce", 2, SHA224_BLOCK_SIZE, 32, SHA224_DIGEST_SIZE,
		       __sha256_ctx, sun60i_ce_sha256_layout, sun60i_ce_sha224_iv),
	SUN60I_CE_HASH("sha256", "sha256-sun60i-ce", 3, SHA256_BLOCK_SIZE, 32, SHA256_DIGEST_SIZE,
		       __sha256_ctx, sun60i_ce_sha256_layout, sun60i_ce_sha256_iv),
	SUN60I_CE_HASH("sha384", "sha384-sun60i-ce", 4, SHA384_BLOCK_SIZE, 64, SHA384_DIGEST_SIZE,
		       __sha512_ctx, sun60i_ce_sha512_layout, sun60i_ce_sha384_iv),
	SUN60I_CE_HASH("sha512", "sha512-sun60i-ce", 5, SHA512_BLOCK_SIZE, 64, SHA512_DIGEST_SIZE,
		       __sha512_ctx, sun60i_ce_sha512_layout, sun60i_ce_sha512_iv),
};


/* ---- true random number generator ---- */

#define CE_RNG_METHOD_TRNG	(2 << 8)
#define CE_RNG_HASH_SHA256	3
#define CE_RNG_CHUNK		32	/* the engine produces whole 32-byte blocks */
#define CE_RNG_MAX		SZ_4K

static int sun60i_ce_rng_read(struct hwrng *rng, void *data, size_t max, bool wait)
{
	struct sun60i_ce *ce = container_of(rng, struct sun60i_ce, rng);
	struct sun60i_ce_htask *t = (void *)ce->task;
	size_t len = min_t(size_t, round_up(max, CE_RNG_CHUNK), CE_RNG_MAX);
	int ret;

	if (!wait && !mutex_trylock(&ce->lock))
		return 0;
	if (wait)
		mutex_lock(&ce->lock);

	memset(t, 0, sizeof(*t));
	t->comm_ctl = cpu_to_le32(CE_HASH_LAST | BIT(16));
	t->main_cmd = cpu_to_le32(CE_RNG_METHOD_TRNG | CE_RNG_HASH_SHA256);
	sun60i_ce_addr(t->sg[0].dst, ce->xbuf_dma);
	t->sg[0].dst_len = cpu_to_le32(len);
	ret = sun60i_ce_run(ce, CE_TLR_HASH);
	if (!ret) {
		len = min(len, max);
		memcpy(data, ce->xbuf, len);
		memzero_explicit(ce->xbuf, CE_RNG_MAX);
		ret = len;
	}
	mutex_unlock(&ce->lock);
	return ret;
}

static int sun60i_ce_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct sun60i_ce *ce;
	int irq, ret, i, registered = 0, hregistered = 0;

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
	/* The engine's DMA reaches DRAM through the MSI-lite0 bridge. */
	ce->clks[4].id = "msi-ahb";
	ce->clks[5].id = "msi-mbus";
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
	mutex_init(&ce->lock);
	ce->task = dmam_alloc_coherent(dev, sizeof(*ce->task), &ce->task_dma,
				       GFP_KERNEL);
	if (!ce->task)
		return -ENOMEM;

	ce->xbuf = dmam_alloc_coherent(dev, CE_HASH_SCR_SIZE, &ce->xbuf_dma,
				       GFP_KERNEL);
	if (!ce->xbuf)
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
	sun60i_ce_xts.ce = ce;
	ret = crypto_engine_register_skcipher(&sun60i_ce_xts.alg);
	if (ret) {
		dev_err(dev, "failed to register xts(aes): %d\n", ret);
		goto err_algs;
	}
	for (i = 0; i < ARRAY_SIZE(sun60i_ce_hashes); i++) {
		sun60i_ce_hashes[i].ce = ce;
		ret = crypto_engine_register_ahash(&sun60i_ce_hashes[i].alg);
		if (ret) {
			dev_err(dev, "failed to register %s: %d\n",
				sun60i_ce_hashes[i].alg.base.halg.base.cra_name, ret);
			goto err_hashes;
		}
		hregistered++;
	}
	sun60i_ce_gcm.ce = ce;
	ret = crypto_engine_register_aead(&sun60i_ce_gcm.alg);
	if (ret) {
		dev_err(dev, "failed to register gcm(aes): %d\n", ret);
		goto err_hashes;
	}

	snprintf(ce->rng_name, sizeof(ce->rng_name), "%s-trng", dev_name(dev));
	ce->rng.name = ce->rng_name;
	ce->rng.read = sun60i_ce_rng_read;
	/* quality stays 0: the entropy has not been characterised, so it is not credited */
	ret = devm_hwrng_register(dev, &ce->rng);
	if (ret)
		dev_warn(dev, "failed to register the TRNG: %d\n", ret);
	return 0;

err_hashes:
	crypto_engine_unregister_skcipher(&sun60i_ce_xts.alg);
	while (hregistered--)
		crypto_engine_unregister_ahash(&sun60i_ce_hashes[hregistered].alg);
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

	crypto_engine_unregister_aead(&sun60i_ce_gcm.alg);
	for (i = 0; i < ARRAY_SIZE(sun60i_ce_hashes); i++)
		crypto_engine_unregister_ahash(&sun60i_ce_hashes[i].alg);
	crypto_engine_unregister_skcipher(&sun60i_ce_xts.alg);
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

static int sun60i_ce_suspend(struct device *dev)
{
	struct sun60i_ce *ce = dev_get_drvdata(dev);

	/* Waits for a running task, then refuses new ones until resume. */
	guard(mutex)(&ce->lock);
	ce->suspended = true;
	return 0;
}

static int sun60i_ce_resume(struct device *dev)
{
	struct sun60i_ce *ce = dev_get_drvdata(dev);

	guard(mutex)(&ce->lock);
	ce->suspended = false;
	return 0;
}

static DEFINE_SIMPLE_DEV_PM_OPS(sun60i_ce_pm_ops, sun60i_ce_suspend,
				sun60i_ce_resume);

static struct platform_driver sun60i_ce_driver = {
	.probe = sun60i_ce_probe,
	.remove = sun60i_ce_remove,
	.driver = {
		.name = "sun60i-ce",
		.of_match_table = sun60i_ce_of_match,
		.pm = pm_sleep_ptr(&sun60i_ce_pm_ops),
	},
};
module_platform_driver(sun60i_ce_driver);

MODULE_DESCRIPTION("Allwinner A733 crypto engine driver");
MODULE_LICENSE("GPL");
