// SPDX-License-Identifier: GPL-2.0
/* Lab test for the A733 sun60i-ce engine: hw vs software AES in-kernel. */
#include <crypto/aead.h>
#include <crypto/hash.h>
#include <crypto/internal/hash.h>
#include <crypto/skcipher.h>
#include <linux/crypto.h>
#include <linux/err.h>
#include <linux/kthread.h>
#include <linux/module.h>
#include <linux/random.h>
#include <linux/scatterlist.h>
#include <linux/slab.h>
#include <linux/completion.h>

static int fails;
static atomic_t total = ATOMIC_INIT(0);
static int threads = 4;
static int iters = 150;
static int align = 0;
static int same = 0;
static int probe = 0;
static int ctr = 1;
static bool ctrmode;
static bool xtsmode;
static unsigned int blk = 16;
static int hash = 1;
static int hiters = 200;
module_param(threads, int, 0);
module_param(iters, int, 0);
module_param(align, int, 0);
module_param(same, int, 0);
module_param(probe, int, 0);
module_param(hash, int, 0);
module_param(ctr, int, 0);
static int des = 1;
module_param(des, int, 0);
static int xts = 1;
module_param(xts, int, 0);
static int gcm = 1;
module_param(gcm, int, 0);
module_param(hiters, int, 0);
static int sm4ctr = 1;
module_param(sm4ctr, int, 0);

#define FAIL(fmt, ...) do { pr_err("cetest: FAIL " fmt "\n", ##__VA_ARGS__); fails++; } while (0)

struct ctx {
	struct crypto_skcipher *hw, *sw;
	bool cbc;
};

static int run(struct crypto_skcipher *tfm, struct scatterlist *src, struct scatterlist *dst,
	       unsigned int len, u8 *iv, bool enc)
{
	struct skcipher_request *req;
	DECLARE_CRYPTO_WAIT(wait);
	int ret;

	req = skcipher_request_alloc(tfm, GFP_KERNEL);
	if (!req)
		return -ENOMEM;
	skcipher_request_set_callback(req, CRYPTO_TFM_REQ_MAY_BACKLOG | CRYPTO_TFM_REQ_MAY_SLEEP,
				      crypto_req_done, &wait);
	skcipher_request_set_crypt(req, src, dst, len, iv);
	ret = crypto_wait_req(enc ? crypto_skcipher_encrypt(req) : crypto_skcipher_decrypt(req), &wait);
	skcipher_request_free(req);
	return ret;
}

/* Build a scatterlist over buf with the given chunk lengths (last takes the rest). */
static int mksg(struct scatterlist **out, u8 *buf, unsigned int len, unsigned int nchunks)
{
	struct scatterlist *sg;
	unsigned int i, off = 0, n = nchunks ? nchunks : 1;

	sg = kmalloc_array(n, sizeof(*sg), GFP_KERNEL);
	if (!sg)
		return -ENOMEM;
	sg_init_table(sg, n);
	for (i = 0; i < n; i++) {
		unsigned int l = i == n - 1 ? len - off : max(1U, get_random_u32_below(len - off - (n - 1 - i)));

		if (i != n - 1 && l > len - off - (n - 1 - i))
			l = len - off - (n - 1 - i);
		if (align && i != n - 1) {
			l = max(16U, l & ~15U);
			if (l > len - off - 16 * (n - 1 - i))
				l = len - off - 16 * (n - 1 - i);
		}
		sg_set_buf(&sg[i], buf + off, l);
		off += l;
	}
	*out = sg;
	return 0;
}

static noinline_for_stack void one(struct ctx *c, const char *tag, unsigned int keylen, unsigned int len,
		unsigned int nsrc, unsigned int ndst, bool cbc, bool inplace)
{
	u8 key[32], iv[16], ivhw[16], ivsw[16];
	u8 *in = kmalloc(len, GFP_KERNEL), *hw = kmalloc(len, GFP_KERNEL), *sw = kmalloc(len, GFP_KERNEL), *rt = kmalloc(len, GFP_KERNEL);
	struct scatterlist *s1 = NULL, *d1 = NULL, *s2 = NULL, *d2 = NULL;
	int r1, r2;

	atomic_inc(&total);
	nsrc = min(nsrc, len);
	ndst = min(ndst, len);
	if (!in || !hw || !sw || !rt) {
		FAIL("%s alloc", tag);
		goto out;
	}
	get_random_bytes(key, keylen);
	get_random_bytes(in, len);
	get_random_bytes(iv, 16);
	if (ctrmode && (get_random_u32() & 1)) {
		/* counter close to a 64-bit (and sometimes 128-bit) carry */
		memset(iv + (get_random_u32() & 1 ? 0 : 8), 0xff, 8);
		iv[15] = 0xff - get_random_u32_below(4);
	}
	memcpy(ivhw, iv, 16);
	memcpy(ivsw, iv, 16);
	if (crypto_skcipher_setkey(c->hw, key, keylen) || crypto_skcipher_setkey(c->sw, key, keylen)) {
		FAIL("%s setkey", tag);
		goto out;
	}
	if (inplace)
		memcpy(hw, in, len);
	mksg(&s1, inplace ? hw : in, len, nsrc);
	mksg(&d1, hw, len, inplace ? nsrc : ndst);
	if (inplace) {
		kfree(d1);
		d1 = s1;
	}
	mksg(&s2, in, len, 1);
	mksg(&d2, sw, len, 1);
	r1 = run(c->hw, s1, d1, len, cbc ? ivhw : NULL, true);
	r2 = run(c->sw, s2, d2, len, cbc ? ivsw : NULL, true);
	if (r1 || r2 || memcmp(hw, sw, len)) {
		unsigned int k = 0, i2;
		char lb[160];
		int p = 0;

		while (k < len && hw[k] == sw[k])
			k++;
		for (i2 = 0; i2 < (inplace ? nsrc : nsrc) && p < 120; i2++)
			p += scnprintf(lb + p, sizeof(lb) - p, "%u,", s1[i2].length);
		p += scnprintf(lb + p, sizeof(lb) - p, "|");
		if (!inplace)
			for (i2 = 0; i2 < ndst && p < 150; i2++)
				p += scnprintf(lb + p, sizeof(lb) - p, "%u,", d1[i2].length);
		if (ctrmode || xtsmode)
			pr_err("cetest: ctr dbg key=%*phN iv=%*phN in=%*phN hw=%*phN sw=%*phN\n", keylen, key, 16, iv, min(len, 16U), in, min(len, 16U), hw, min(len, 16U), sw);
		FAIL("%s enc len=%u nsrc=%u ndst=%u inplace=%d r=%d/%d first_diff=%u sg=%s", tag, len, nsrc, ndst, inplace, r1, r2, k, lb);
		goto out;
	}
	/* Only CBC chains the last ciphertext block into the IV.  XTS request
	 * IV semantics differ between implementations (xts-aes-ce advances
	 * it to the next tweak); the ciphertext comparison above covers it.
	 */
	if (cbc && !xtsmode && memcmp(ivhw, ivsw, blk)) {
		FAIL("%s enc output IV differs", tag);
		goto out;
	}
	/* decrypt hw output with hw and compare to input */
	{
		struct scatterlist *s3, *d3;
		u8 ivd[16];

		memcpy(ivd, iv, 16);
		memcpy(rt, hw, len);
		mksg(&s3, rt, len, nsrc);
		d3 = s3;
		r1 = run(c->hw, s3, d3, len, cbc ? ivd : NULL, false);
		/* Only CBC chains the last ciphertext block into the IV. */
		if (r1 || memcmp(rt, in, len))
			FAIL("%s dec round trip len=%u r=%d", tag, len, r1);
		else if (cbc && !ctrmode && !xtsmode && memcmp(ivd, hw + len - blk, blk))
			FAIL("%s dec output IV wrong", tag);
		kfree(s3);
	}
out:
	if (d1 != s1)
		kfree(d1);
	kfree(s1);
	kfree(s2);
	kfree(d2);
	kfree(in);
	kfree(hw);
	kfree(sw);
	kfree(rt);
}

static int worker(void *arg)
{
	struct ctx *c = arg;
	int i;

	for (i = 0; i < iters; i++) {
		static const unsigned int kl[] = { 16, 24, 32 };
		bool cbc = c->cbc;
		unsigned int len = 16 * (1 + get_random_u32_below(512));
		unsigned int n = 1 + get_random_u32_below(12);

		/* each worker has its own tfm pair, set below */
		one(c, cbc ? "cbc" : "ecb", kl[get_random_u32_below(3)], len, n, 1 + get_random_u32_below(12), cbc,
		    get_random_u32() & 1);
	}
	return 0;
}

struct wk {
	struct ctx c;
	struct completion done;
	struct task_struct *t;
};

static int wk_fn(void *arg)
{
	struct wk *w = arg;

	worker(&w->c);
	complete(&w->done);
	return 0;
}


/*
 * Two-entry splits of a 4 KiB ECB request, one per 16-byte step. The driver
 * bounces multi-entry requests, so no 'F' is expected (crypto-engine record).
 */
static void do_probe(void)
{
	struct crypto_skcipher *hw = crypto_alloc_skcipher("ecb-aes-sun60i-ce", 0, 0);
	struct crypto_skcipher *sw = crypto_alloc_skcipher("ecb(aes-lib)", 0, 0);
	u8 key[16], *in = kmalloc(4096, GFP_KERNEL), *o1 = kmalloc(4096, GFP_KERNEL), *o2 = kmalloc(4096, GFP_KERNEL);
	char map[300];
	struct scatterlist s[2], d[2], ss, dd;
	unsigned int x, p = 0;

	get_random_bytes(key, 16);
	get_random_bytes(in, 4096);
	crypto_skcipher_setkey(hw, key, 16);
	crypto_skcipher_setkey(sw, key, 16);
	sg_init_one(&ss, in, 4096);
	sg_init_one(&dd, o2, 4096);
	run(sw, &ss, &dd, 4096, NULL, true);
	for (x = 16; x < 4096; x += 16) {
		sg_init_table(s, 2);
		sg_init_table(d, 2);
		sg_set_buf(&s[0], in, x);
		sg_set_buf(&s[1], in + x, 4096 - x);
		sg_set_buf(&d[0], o1, x);
		sg_set_buf(&d[1], o1 + x, 4096 - x);
		memset(o1, 0, 4096);
		run(hw, s, d, 4096, NULL, true);
		map[p++] = memcmp(o1, o2, 4096) ? 'F' : '.';
		if (p == 128 || x + 16 >= 4096) {
			map[p] = 0;
			pr_info("cetest: probe x=%u..: %s\n", x - (p - 1) * 16, map);
			p = 0;
		}
	}
	kfree(in);
	kfree(o1);
	kfree(o2);
	crypto_free_skcipher(hw);
	crypto_free_skcipher(sw);
}

/* ---- hashes: hw ahash vs the software shash of the same algorithm ---- */

static const struct { const char *alg, *drv; } halgs[] = {
	{ "md5", "md5-sun60i-ce" }, { "sha1", "sha1-sun60i-ce" }, { "sha224", "sha224-sun60i-ce" },
	{ "sha256", "sha256-sun60i-ce" }, { "sha384", "sha384-sun60i-ce" }, { "sha512", "sha512-sun60i-ce" },
};

static int hwait(struct ahash_request *req, int ret, struct crypto_wait *w)
{
	return crypto_wait_req(ret, w);
}

/*
 * Hash @buf[0..len) on the engine in 1..4 chunks using a random mix of
 * update/finup/final, with an export/import round trip in the middle, and
 * compare to the software digest.
 */
static void hone(struct crypto_ahash *hw, struct crypto_shash *sw, const char *tag, u8 *buf, unsigned int len,
		 bool pieces)
{
	unsigned int ds = crypto_ahash_digestsize(hw), off = 0, nchunks = pieces ? 1 + get_random_u32_below(4) : 0;
	u8 d1[64], d2[64];
	struct ahash_request *req = ahash_request_alloc(hw, GFP_KERNEL);
	void *state = kmalloc(crypto_ahash_statesize(hw), GFP_KERNEL);
	DECLARE_CRYPTO_WAIT(wait);
	struct scatterlist sg;
	int ret;

	atomic_inc(&total);
	if (!req || !state) {
		FAIL("%s alloc", tag);
		goto out;
	}
	ahash_request_set_callback(req, CRYPTO_TFM_REQ_MAY_BACKLOG | CRYPTO_TFM_REQ_MAY_SLEEP, crypto_req_done,
				   &wait);
	memset(d1, 0xcc, sizeof(d1));
	if (!pieces) {
		sg_init_one(&sg, buf, len ? len : 1);
		ahash_request_set_crypt(req, &sg, d1, len);
		ret = hwait(req, crypto_ahash_digest(req), &wait);
	} else {
		ret = hwait(req, crypto_ahash_init(req), &wait);
		while (!ret && nchunks) {
			bool lastchunk = nchunks == 1;
			unsigned int l = lastchunk ? len - off : get_random_u32_below(len - off + 1);
			bool use_finup = lastchunk && (get_random_u32() & 1);

			nchunks--;
			sg_init_one(&sg, buf + off, l ? l : 1);
			ahash_request_set_crypt(req, &sg, d1, l);
			if (use_finup)
				ret = hwait(req, crypto_ahash_finup(req), &wait);
			else
				ret = hwait(req, crypto_ahash_update(req), &wait);
			off += l;
			if (ret)
				break;
			if (lastchunk && !use_finup) {
				ahash_request_set_crypt(req, NULL, d1, 0);
				ret = hwait(req, crypto_ahash_final(req), &wait);
			} else if (!lastchunk && (get_random_u32() & 1)) {
				ret = crypto_ahash_export(req, state);
				if (!ret)
					ret = crypto_ahash_import(req, state);
			}
		}
	}
	if (ret) {
		FAIL("%s len=%u pieces=%d ret=%d", tag, len, pieces, ret);
		goto out;
	}
	{
		SHASH_DESC_ON_STACK(desc, sw);

		desc->tfm = sw;
		crypto_shash_digest(desc, buf, len, d2);
	}
	if (memcmp(d1, d2, ds))
		FAIL("%s len=%u pieces=%d digest differs", tag, len, pieces);
out:
	ahash_request_free(req);
	kfree(state);
}

/*
 * Move a partial hash between the engine and the software shash in the
 * standard export format, in both directions, and check the result. Also
 * compare the core state after a block-aligned prefix.
 */
static void hxfer(struct crypto_ahash *hw, struct crypto_shash *sw, const char *tag, u8 *buf, unsigned int l1,
		  unsigned int len)
{
	unsigned int ds = crypto_ahash_digestsize(hw), ss = crypto_ahash_statesize(hw);
	struct ahash_request *req = ahash_request_alloc(hw, GFP_KERNEL);
	u8 *s1 = kzalloc(ss, GFP_KERNEL), *s2 = kzalloc(ss, GFP_KERNEL);
	SHASH_DESC_ON_STACK(desc, sw);
	DECLARE_CRYPTO_WAIT(wait);
	struct scatterlist sg;
	u8 ref[64], d[64];
	int ret;

	atomic_inc(&total);
	desc->tfm = sw;
	if (!req || !s1 || !s2) {
		FAIL("%s xfer alloc", tag);
		goto out;
	}
	if (ss != crypto_shash_statesize(sw)) {
		FAIL("%s statesize hw=%u sw=%u", tag, ss, crypto_shash_statesize(sw));
		goto out;
	}
	ahash_request_set_callback(req, CRYPTO_TFM_REQ_MAY_BACKLOG | CRYPTO_TFM_REQ_MAY_SLEEP, crypto_req_done,
				   &wait);
	crypto_shash_digest(desc, buf, len, ref);

	/* engine -> software */
	sg_init_one(&sg, buf, l1 ? l1 : 1);
	ahash_request_set_crypt(req, &sg, NULL, l1);
	ret = hwait(req, crypto_ahash_init(req), &wait) ?: hwait(req, crypto_ahash_update(req), &wait) ?:
	      crypto_ahash_export(req, s1);
	if (!ret) {
		ret = crypto_shash_import(desc, s1) ?: crypto_shash_finup(desc, buf + l1, len - l1, d);
		if (!ret && memcmp(d, ref, ds))
			FAIL("%s hw->sw l1=%u len=%u digest differs", tag, l1, len);
	}
	if (ret)
		FAIL("%s hw->sw l1=%u len=%u ret=%d", tag, l1, len, ret);

	/* software -> engine */
	ret = crypto_shash_init(desc) ?: crypto_shash_update(desc, buf, l1) ?: crypto_shash_export(desc, s2);
	if (!ret) {
		if (memcmp(s1, s2, ss))
			FAIL("%s l1=%u exported state differs", tag, l1);
		memset(d, 0xcc, sizeof(d));
		sg_init_one(&sg, buf + l1, len - l1 ? len - l1 : 1);
		ahash_request_set_crypt(req, &sg, d, len - l1);
		ret = crypto_ahash_import(req, s2) ?: hwait(req, crypto_ahash_finup(req), &wait);
		if (!ret && memcmp(d, ref, ds))
			FAIL("%s sw->hw l1=%u len=%u digest differs", tag, l1, len);
	}
	if (ret)
		FAIL("%s sw->hw l1=%u len=%u ret=%d", tag, l1, len, ret);

	/* core state after a block-aligned prefix */
	if (l1 % crypto_ahash_blocksize(hw) == 0) {
		memset(s1, 0, ss);
		memset(s2, 0, ss);
		sg_init_one(&sg, buf, l1 ? l1 : 1);
		ahash_request_set_crypt(req, &sg, NULL, l1);
		ret = hwait(req, crypto_ahash_init(req), &wait) ?: hwait(req, crypto_ahash_update(req), &wait) ?:
		      crypto_ahash_export_core(req, s1) ?: crypto_shash_init(desc) ?:
		      crypto_shash_update(desc, buf, l1) ?: crypto_shash_export_core(desc, s2);
		if (ret)
			FAIL("%s core l1=%u ret=%d", tag, l1, ret);
		else if (memcmp(s1, s2, ss))
			FAIL("%s core l1=%u state differs", tag, l1);
	}
out:
	ahash_request_free(req);
	kfree(s1);
	kfree(s2);
}

/* hmac(<engine hash>) against the software hmac of the same hash. */
static void hmacone(struct crypto_ahash *hw, struct crypto_shash *sw, const char *tag, u8 *buf, unsigned int len,
		    unsigned int klen, bool pieces)
{
	unsigned int ds = crypto_ahash_digestsize(hw), l1 = pieces ? get_random_u32_below(len + 1) : 0;
	struct ahash_request *req = ahash_request_alloc(hw, GFP_KERNEL);
	SHASH_DESC_ON_STACK(desc, sw);
	DECLARE_CRYPTO_WAIT(wait);
	struct scatterlist sg;
	u8 key[300], d1[64], d2[64];
	int ret;

	atomic_inc(&total);
	if (!req) {
		FAIL("%s hmac alloc", tag);
		return;
	}
	get_random_bytes(key, klen);
	ahash_request_set_callback(req, CRYPTO_TFM_REQ_MAY_BACKLOG | CRYPTO_TFM_REQ_MAY_SLEEP, crypto_req_done,
				   &wait);
	memset(d1, 0xcc, sizeof(d1));
	ret = crypto_ahash_setkey(hw, key, klen) ?: crypto_shash_setkey(sw, key, klen);
	if (!ret && !pieces) {
		sg_init_one(&sg, buf, len ? len : 1);
		ahash_request_set_crypt(req, &sg, d1, len);
		ret = hwait(req, crypto_ahash_digest(req), &wait);
	} else if (!ret) {
		sg_init_one(&sg, buf, l1 ? l1 : 1);
		ahash_request_set_crypt(req, &sg, d1, l1);
		ret = hwait(req, crypto_ahash_init(req), &wait) ?: hwait(req, crypto_ahash_update(req), &wait);
		if (!ret) {
			sg_init_one(&sg, buf + l1, len - l1 ? len - l1 : 1);
			ahash_request_set_crypt(req, &sg, d1, len - l1);
			ret = hwait(req, crypto_ahash_finup(req), &wait);
		}
	}
	if (!ret) {
		desc->tfm = sw;
		ret = crypto_shash_digest(desc, buf, len, d2);
	}
	if (ret)
		FAIL("%s hmac klen=%u len=%u l1=%u ret=%d", tag, klen, len, l1, ret);
	else if (memcmp(d1, d2, ds))
		FAIL("%s hmac klen=%u len=%u l1=%u digest differs", tag, klen, len, l1);
	ahash_request_free(req);
}

static void hash_xfer_hmac(const char *alg, const char *drv, u8 *buf)
{
	static const unsigned int kls[] = { 0, 1, 20, 63, 64, 65, 127, 128, 129, 299 };
	char hn[64], sn[64];
	struct crypto_ahash *hw = crypto_alloc_ahash(drv, 0, 0);
	struct crypto_shash *sw = crypto_alloc_shash(alg, 0, 0);
	unsigned int bs, i;

	if (IS_ERR(hw) || IS_ERR(sw)) {
		FAIL("alloc %s hw=%d sw=%d", alg, PTR_ERR_OR_ZERO(hw), PTR_ERR_OR_ZERO(sw));
		goto out;
	}
	bs = crypto_ahash_blocksize(hw);
	{
		const unsigned int l1s[] = { 0, 1, bs - 1, bs, bs + 1, 2 * bs, 3 * bs - 1, 1000, 32768, 40000 };

		for (i = 0; i < ARRAY_SIZE(l1s); i++)
			hxfer(hw, sw, alg, buf, l1s[i], l1s[i] + get_random_u32_below(3000));
	}
	crypto_free_ahash(hw);
	crypto_free_shash(sw);

	snprintf(hn, sizeof(hn), "hmac(%s)", drv);
	snprintf(sn, sizeof(sn), "hmac(%s)", alg);
	hw = crypto_alloc_ahash(hn, 0, 0);
	sw = crypto_alloc_shash(sn, 0, 0);
	if (IS_ERR(hw) || IS_ERR(sw)) {
		FAIL("alloc %s hw=%d sw=%d", hn, PTR_ERR_OR_ZERO(hw), PTR_ERR_OR_ZERO(sw));
		hw = NULL;
		sw = NULL;
		goto out;
	}
	pr_info("cetest: %s -> %s, sw -> %s\n", hn, crypto_ahash_driver_name(hw), crypto_shash_driver_name(sw));
	for (i = 0; i < ARRAY_SIZE(kls); i++) {
		hmacone(hw, sw, hn, buf, get_random_u32_below(5000), kls[i], false);
		hmacone(hw, sw, hn, buf, get_random_u32_below(5000), kls[i], true);
	}
	for (i = 0; i < hiters / 4; i++)
		hmacone(hw, sw, hn, buf + get_random_u32_below(1 << 10), get_random_u32_below(1 << 16),
			get_random_u32_below(300), i & 1);
out:
	if (!IS_ERR_OR_NULL(hw))
		crypto_free_ahash(hw);
	if (!IS_ERR_OR_NULL(sw))
		crypto_free_shash(sw);
}

/* ---- AEAD: gcm-aes-sun60i-ce vs the software gcm(aes) ---- */

static int aead_do(struct crypto_aead *tfm, bool enc, u8 *src, u8 *dst, unsigned int assoclen, unsigned int len,
		   u8 *iv, bool split)
{
	struct aead_request *req = aead_request_alloc(tfm, GFP_KERNEL);
	unsigned int total = assoclen + len + crypto_aead_authsize(tfm);
	struct scatterlist ss[3], ds[3];
	DECLARE_CRYPTO_WAIT(wait);
	u8 ivc[12];
	int ret;

	if (!req)
		return -ENOMEM;
	memcpy(ivc, iv, 12);
	/* split: three entries at random points of the buffer */
	if (split && total >= 3) {
		unsigned int a = 1 + get_random_u32_below(total - 2), b = a + 1 + get_random_u32_below(total - a - 1);

		sg_init_table(ss, 3);
		sg_set_buf(&ss[0], src, a);
		sg_set_buf(&ss[1], src + a, b - a);
		sg_set_buf(&ss[2], src + b, total - b);
		sg_init_table(ds, 3);
		sg_set_buf(&ds[0], dst, b);
		sg_set_buf(&ds[1], dst + b, 1);
		sg_set_buf(&ds[2], dst + b + 1, total + 16 - b - 1);
	} else {
		sg_init_one(ss, src, total ? total : 1);
		sg_init_one(ds, dst, total + 16);
	}
	aead_request_set_callback(req, CRYPTO_TFM_REQ_MAY_BACKLOG | CRYPTO_TFM_REQ_MAY_SLEEP, crypto_req_done, &wait);
	aead_request_set_crypt(req, ss, src == dst ? ss : ds, enc ? len : len + crypto_aead_authsize(tfm), ivc);
	aead_request_set_ad(req, assoclen);
	ret = crypto_wait_req(enc ? crypto_aead_encrypt(req) : crypto_aead_decrypt(req), &wait);
	aead_request_free(req);
	return ret;
}

static void aeadone(struct crypto_aead *hw, struct crypto_aead *sw, unsigned int klen, unsigned int as,
		    unsigned int assoclen, unsigned int len, bool inplace, bool split)
{
	unsigned int tot = assoclen + len + as;
	u8 *p = kmalloc(tot + 32, GFP_KERNEL), *c1 = kmalloc(tot + 32, GFP_KERNEL);
	u8 *c2 = kmalloc(tot + 32, GFP_KERNEL), *d = kmalloc(tot + 32, GFP_KERNEL);
	u8 key[32], iv[12];
	int ret, which;

	atomic_inc(&total);
	if (!p || !c1 || !c2 || !d) {
		FAIL("gcm alloc len=%u", len);
		goto out;
	}
	get_random_bytes(key, sizeof(key));
	get_random_bytes(iv, sizeof(iv));
	get_random_bytes(p, tot);
	ret = crypto_aead_setkey(hw, key, klen) ?: crypto_aead_setkey(sw, key, klen) ?:
	      crypto_aead_setauthsize(hw, as) ?: crypto_aead_setauthsize(sw, as);
	if (ret) {
		FAIL("gcm setkey/authsize klen=%u as=%u ret=%d", klen, as, ret);
		goto out;
	}
	/* encrypt on both, compare ciphertext and tag */
	memcpy(c1, p, tot);
	memcpy(c2, p, tot);
	ret = aead_do(hw, true, c1, inplace ? c1 : d, assoclen, len, iv, split);
	if (!inplace && !ret)
		memcpy(c1 + assoclen, d + assoclen, len + as);
	if (ret || aead_do(sw, true, c2, c2, assoclen, len, iv, false)) {
		FAIL("gcm enc klen=%u as=%u ad=%u len=%u ret=%d", klen, as, assoclen, len, ret);
		goto out;
	}
	if (memcmp(c1 + assoclen, c2 + assoclen, len + as)) {
		FAIL("gcm enc klen=%u as=%u ad=%u len=%u inplace=%d split=%d output differs", klen, as, assoclen,
		     len, inplace, split);
		goto out;
	}
	/* decrypt the software output on the engine */
	memcpy(c1, c2, tot);
	ret = aead_do(hw, false, c1, inplace ? c1 : d, assoclen, len, iv, split);
	if (!inplace && !ret)
		memcpy(c1 + assoclen, d + assoclen, len);
	if (ret || memcmp(c1 + assoclen, p + assoclen, len)) {
		FAIL("gcm dec klen=%u as=%u ad=%u len=%u inplace=%d split=%d ret=%d", klen, as, assoclen, len,
		     inplace, split, ret);
		goto out;
	}
	/* a changed tag, ciphertext or AAD byte must be rejected */
	which = get_random_u32_below(3);
	if (which == 1 && !len)
		which = 0;
	if (which == 2 && !assoclen)
		which = 0;
	memcpy(c1, c2, tot);
	c1[which == 0 ? assoclen + len + get_random_u32_below(as) :
	   which == 1 ? assoclen + get_random_u32_below(len) : get_random_u32_below(assoclen)] ^=
		1 << get_random_u32_below(8);
	ret = aead_do(hw, false, c1, inplace ? c1 : d, assoclen, len, iv, split);
	if (ret != -EBADMSG)
		FAIL("gcm tamper(%d) klen=%u as=%u ad=%u len=%u ret=%d (want -EBADMSG)", which, klen, as, assoclen,
		     len, ret);
out:
	kfree(p);
	kfree(c1);
	kfree(c2);
	kfree(d);
}

static void gcm_run(void)
{
	static const unsigned int lens[] = { 0, 1, 15, 16, 17, 31, 32, 33, 255, 4095, 4096, 4097, 65536, 70000 };
	static const unsigned int ads[] = { 0, 1, 16, 20, 31, 256 };
	static const unsigned int ass[] = { 4, 8, 12, 13, 14, 15, 16 };
	struct crypto_aead *hw = crypto_alloc_aead("gcm-aes-sun60i-ce", 0, 0);
	struct crypto_aead *sw = crypto_alloc_aead("gcm(aes)", 0, CRYPTO_ALG_ASYNC);
	unsigned int i, j, before = fails;

	if (IS_ERR(hw) || IS_ERR(sw)) {
		FAIL("alloc gcm hw=%d sw=%d", PTR_ERR_OR_ZERO(hw), PTR_ERR_OR_ZERO(sw));
		goto out;
	}
	pr_info("cetest: gcm-aes-sun60i-ce -> %s, sw -> %s\n", crypto_aead_driver_name(hw),
		crypto_aead_driver_name(sw));
	for (i = 0; i < ARRAY_SIZE(lens); i++)
		for (j = 0; j < ARRAY_SIZE(ads); j++)
			aeadone(hw, sw, 16 + 8 * ((i + j) % 3), ass[(i + j) % ARRAY_SIZE(ass)], ads[j], lens[i],
				(i + j) & 1, (i + j) & 2);
	for (i = 0; i < hiters; i++)
		aeadone(hw, sw, 16 + 8 * (i % 3), ass[i % ARRAY_SIZE(ass)], get_random_u32_below(300),
			get_random_u32_below(20000), i & 1, i & 2);
	/* over the hardware limit: the fallback */
	aeadone(hw, sw, 32, 16, 64, (1 << 20) + 100, true, false);
	pr_info("cetest: gcm done, fails=%d\n", fails - before);
out:
	if (!IS_ERR_OR_NULL(hw))
		crypto_free_aead(hw);
	if (!IS_ERR_OR_NULL(sw))
		crypto_free_aead(sw);
}

static void hash_run(void)
{
	static const unsigned int edge[] = { 0, 1, 55, 56, 63, 64, 65, 111, 112, 127, 128, 129, 191, 192, 4095, 4096,
					     32704, 32767, 32768, 32769, 65536, 70000 };
	u8 *buf = kmalloc(1 << 17, GFP_KERNEL);
	int a, i;

	if (!buf)
		return;
	for (a = 0; a < ARRAY_SIZE(halgs); a++) {
		struct crypto_ahash *hw = crypto_alloc_ahash(halgs[a].drv, 0, 0);
		struct crypto_shash *sw = crypto_alloc_shash(halgs[a].alg, 0, 0);
		int before = fails;

		if (IS_ERR(hw) || IS_ERR(sw)) {
			FAIL("alloc %s hw=%d sw=%d", halgs[a].alg, PTR_ERR_OR_ZERO(hw), PTR_ERR_OR_ZERO(sw));
			continue;
		}
		pr_info("cetest: %s -> %s, sw -> %s\n", halgs[a].drv, crypto_ahash_driver_name(hw),
			crypto_shash_driver_name(sw));
		get_random_bytes(buf, 1 << 17);
		for (i = 0; i < ARRAY_SIZE(edge); i++) {
			hone(hw, sw, halgs[a].alg, buf, edge[i], false);
			hone(hw, sw, halgs[a].alg, buf, edge[i], true);
		}
		for (i = 0; i < hiters; i++) {
			unsigned int len = get_random_u32_below(1 << 16);

			hone(hw, sw, halgs[a].alg, buf + get_random_u32_below(1 << 10), len, i & 1);
		}
		crypto_free_ahash(hw);
		crypto_free_shash(sw);
		hash_xfer_hmac(halgs[a].alg, halgs[a].drv, buf);
		pr_info("cetest: %s done, fails=%d\n", halgs[a].alg, fails - before);
	}
	kfree(buf);
}

static noinline_for_stack void sm4ctr_run(void)
{
	struct ctx c;
	unsigned int i;
	/*
	 * ctr(sm4), any length and counters near a carry. Each case is
	 * followed by an ecb(aes) case on the same engine, because an
	 * SM4 CTR operation leaves the engine needing a reset.
	 */
	struct { struct crypto_skcipher *hw, *sw; } aes;
	struct { struct crypto_skcipher *hw, *sw; } sm4;
	static const unsigned int sl[] = { 1, 15, 16, 17, 31, 32, 33, 64, 100, 256, 1000, 4096, 4097, 65536 };
	unsigned int k;

	sm4.hw = crypto_alloc_skcipher("ctr-sm4-sun60i-ce", 0, 0);
	sm4.sw = crypto_alloc_skcipher("ctr(sm4)", 0, CRYPTO_ALG_ASYNC);
	aes.hw = crypto_alloc_skcipher("ecb-aes-sun60i-ce", 0, 0);
	aes.sw = crypto_alloc_skcipher("ecb(aes-lib)", 0, 0);
	if (IS_ERR(sm4.hw) || IS_ERR(sm4.sw) || IS_ERR(aes.hw) || IS_ERR(aes.sw)) {
		FAIL("alloc ctr-sm4 %d %d %d %d", PTR_ERR_OR_ZERO(sm4.hw), PTR_ERR_OR_ZERO(sm4.sw),
		     PTR_ERR_OR_ZERO(aes.hw), PTR_ERR_OR_ZERO(aes.sw));
	} else {
		pr_info("cetest: ctr-sm4-sun60i-ce -> %s, sw -> %s\n", crypto_skcipher_driver_name(sm4.hw),
			crypto_skcipher_driver_name(sm4.sw));
		for (k = 0; k < 40; k++) {
			for (i = 0; i < ARRAY_SIZE(sl); i++) {
				c.hw = sm4.hw;
				c.sw = sm4.sw;
				ctrmode = true;
				one(&c, "ctr-sm4", 16, sl[i], 1 + k % 5, 1 + k % 4, true, k & 1);
				ctrmode = false;
				c.hw = aes.hw;
				c.sw = aes.sw;
				one(&c, "aes-after-sm4ctr", 16 + 8 * (k % 3), 16 * (1 + i), 1, 1, false, false);
			}
		}
	}
	if (!IS_ERR(sm4.hw))
		crypto_free_skcipher(sm4.hw);
	if (!IS_ERR(sm4.sw))
		crypto_free_skcipher(sm4.sw);
	if (!IS_ERR(aes.hw))
		crypto_free_skcipher(aes.hw);
	if (!IS_ERR(aes.sw))
		crypto_free_skcipher(aes.sw);
	
}

static int __init cetest_init(void)
{
	if (gcm == 2) {
		gcm_run();
		pr_info("cetest: RESULT cases=%d fails=%d\n", atomic_read(&total), fails);
		return 0;
	}
	if (hash == 2) {
		hash_run();
		pr_info("cetest: RESULT cases=%d fails=%d\n", atomic_read(&total), fails);
		return 0;
	}
	if (probe) {
		do_probe();
		return 0;
	}
	static const unsigned int lens[] = { 16, 32, 48, 256, 4096, 65536, 1 << 20 };
	struct ctx c;
	struct wk *w;
	int i, j;

	if (sm4ctr == 2)
		goto sm4ctr_only;
	for (int mode = 0; mode < 2; mode++) {
		const char *hwn = mode ? "cbc-aes-sun60i-ce" : "ecb-aes-sun60i-ce";
		const char *swn = mode ? "cbc(aes-lib)" : "ecb(aes-lib)";

		c.hw = crypto_alloc_skcipher(hwn, 0, 0);
		c.sw = crypto_alloc_skcipher(swn, 0, 0);
		if (IS_ERR(c.hw) || IS_ERR(c.sw)) {
			pr_err("cetest: FAIL alloc %s=%d %s=%d\n", hwn, PTR_ERR_OR_ZERO(c.hw), swn, PTR_ERR_OR_ZERO(c.sw));
			return -ENODEV;
		}
		pr_info("cetest: %s -> %s, sw %s -> %s\n", hwn, crypto_skcipher_driver_name(c.hw), swn,
			crypto_skcipher_driver_name(c.sw));
		for (i = 0; i < ARRAY_SIZE(lens); i++)
			for (j = 0; j < 3; j++)
				one(&c, mode ? "cbc" : "ecb", 16 + 8 * j, lens[i], 1, 1, mode, false);
		/* odd splits, >8 entries (bounce path), in-place */
		one(&c, mode ? "cbc" : "ecb", 32, 4096, 5, 7, mode, false);
		one(&c, mode ? "cbc" : "ecb", 32, 4096, 12, 12, mode, false);
		one(&c, mode ? "cbc" : "ecb", 16, 8192, 20, 3, mode, false);
		one(&c, mode ? "cbc" : "ecb", 24, 4096, 7, 7, mode, true);
		crypto_free_skcipher(c.hw);
		crypto_free_skcipher(c.sw);
	}

	/* concurrent threads, each with its own tfms */
	w = kcalloc(threads, sizeof(*w), GFP_KERNEL);
	if (!w) {
		FAIL("no memory for %d threads", threads);
		threads = 0;
	}
	for (i = 0; i < threads; i++) {
		bool cbc = i & 1;

		w[i].c.cbc = cbc;
		w[i].c.hw = crypto_alloc_skcipher(cbc ? "cbc-aes-sun60i-ce" : "ecb-aes-sun60i-ce", 0, 0);
		w[i].c.sw = crypto_alloc_skcipher(cbc ? "cbc(aes-lib)" : "ecb(aes-lib)", 0, 0);
		init_completion(&w[i].done);
	}
	/* Thread i runs CBC when i is odd; each keeps its mode in its ctx. */
	for (i = 0; i < threads; i++) {
		if (IS_ERR(w[i].c.hw) || IS_ERR(w[i].c.sw)) {
			FAIL("alloc thread %d hw=%d sw=%d", i, PTR_ERR_OR_ZERO(w[i].c.hw), PTR_ERR_OR_ZERO(w[i].c.sw));
			complete(&w[i].done);
			continue;
		}
		w[i].t = kthread_run(wk_fn, &w[i], "cetest/%d", i);
		if (IS_ERR(w[i].t)) {
			FAIL("start thread %d: %ld", i, PTR_ERR(w[i].t));
			complete(&w[i].done);
		}
	}
	for (i = 0; i < threads; i++) {
		wait_for_completion(&w[i].done);
		if (!IS_ERR(w[i].c.hw))
			crypto_free_skcipher(w[i].c.hw);
		if (!IS_ERR(w[i].c.sw))
			crypto_free_skcipher(w[i].c.sw);
	}
	kfree(w);

	if (ctr) {
		static const unsigned int clens[] = { 1, 15, 16, 17, 31, 33, 100, 255, 4095, 4097, 65537 };

		c.hw = crypto_alloc_skcipher("ctr-aes-sun60i-ce", 0, 0);
		c.sw = crypto_alloc_skcipher("ctr(aes-lib)", 0, 0);
		if (IS_ERR(c.hw) || IS_ERR(c.sw)) {
			FAIL("alloc ctr hw=%d sw=%d", PTR_ERR_OR_ZERO(c.hw), PTR_ERR_OR_ZERO(c.sw));
		} else {
			int k;

			ctrmode = true;
			pr_info("cetest: ctr-aes-sun60i-ce -> %s, sw -> %s\n", crypto_skcipher_driver_name(c.hw),
				crypto_skcipher_driver_name(c.sw));
			for (k = 0; k < 40; k++)
				for (i = 0; i < ARRAY_SIZE(clens); i++)
					one(&c, "ctr", 16 + 8 * (k % 3), clens[i], 1 + k % 5, 1 + k % 4, true, k & 1 && !(k & 2));
			for (i = 0; i < 400; i++)
				one(&c, "ctr", 16 + 8 * (i % 3), 1 + get_random_u32_below(20000), 1 + get_random_u32_below(8),
				    1 + get_random_u32_below(8), true, i & 1);
			ctrmode = false;
		}
		if (!IS_ERR(c.hw))
			crypto_free_skcipher(c.hw);
		if (!IS_ERR(c.sw))
			crypto_free_skcipher(c.sw);
	}

	if (xts) {
		static const unsigned int xl[] = { 16, 32, 48, 512, 4096, 4112, 65536, 17, 31, 33, 100, 4097 };

		c.hw = crypto_alloc_skcipher("xts-aes-sun60i-ce", 0, 0);
		c.sw = crypto_alloc_skcipher("xts(aes)", 0, CRYPTO_ALG_ASYNC);
		if (IS_ERR(c.hw) || IS_ERR(c.sw)) {
			FAIL("alloc xts hw=%d sw=%d", PTR_ERR_OR_ZERO(c.hw), PTR_ERR_OR_ZERO(c.sw));
		} else {
			int k;

			xtsmode = true;
			pr_info("cetest: xts-aes-sun60i-ce -> %s, sw -> %s\n", crypto_skcipher_driver_name(c.hw),
				crypto_skcipher_driver_name(c.sw));
			for (k = 0; k < 30; k++)
				for (i = 0; i < ARRAY_SIZE(xl); i++)
					one(&c, "xts", 32 + 16 * (k % 3), xl[i], 1 + k % 3, 1 + k % 4, true, !(k % 3));
			for (i = 0; i < 300; i++)
				one(&c, "xts", 32 + 16 * (i % 3), 16 + get_random_u32_below(20000), 1 + get_random_u32_below(6),
				    1 + get_random_u32_below(6), true, i & 2);
			xtsmode = false;
		}
		if (!IS_ERR(c.hw))
			crypto_free_skcipher(c.hw);
		if (!IS_ERR(c.sw))
			crypto_free_skcipher(c.sw);
	}
	if (des) {
		static const struct {
			const char *hw, *sw;
			unsigned int klen, blk;
			bool cbc;
		} dl[] = {
			{ "ecb-des-sun60i-ce", "ecb(des)", 8, 8, false },
			{ "cbc-des-sun60i-ce", "cbc(des)", 8, 8, true },
			{ "ecb-des3-sun60i-ce", "ecb(des3_ede)", 24, 8, false },
			{ "cbc-des3-sun60i-ce", "cbc(des3_ede)", 24, 8, true },
			{ "ecb-sm4-sun60i-ce", "ecb(sm4)", 16, 16, false },
			{ "cbc-sm4-sun60i-ce", "cbc(sm4)", 16, 16, true },
		};
		static const unsigned int ll[] = { 8, 16, 24, 32, 64, 256, 4096, 4104, 8192, 65536 };
		unsigned int a, k;

		for (a = 0; a < ARRAY_SIZE(dl); a++) {
			/* blk is the IV and output size one() compares. */
			blk = dl[a].blk;
			c.hw = crypto_alloc_skcipher(dl[a].hw, 0, 0);
			c.sw = crypto_alloc_skcipher(dl[a].sw, 0, CRYPTO_ALG_ASYNC);
			if (IS_ERR(c.hw) || IS_ERR(c.sw)) {
				FAIL("alloc %s hw=%d sw=%d", dl[a].hw, PTR_ERR_OR_ZERO(c.hw), PTR_ERR_OR_ZERO(c.sw));
			} else {
				pr_info("cetest: %s -> %s, sw -> %s\n", dl[a].hw, crypto_skcipher_driver_name(c.hw),
					crypto_skcipher_driver_name(c.sw));
				for (k = 0; k < 20; k++)
					for (i = 0; i < ARRAY_SIZE(ll); i++)
						one(&c, dl[a].sw, dl[a].klen, round_up(ll[i], blk), 1 + k % 4, 1 + k % 3, dl[a].cbc, k & 1);
				for (i = 0; i < 200; i++)
					one(&c, dl[a].sw, dl[a].klen, blk * (1 + get_random_u32_below(2500 / (blk / 8))),
					    1 + get_random_u32_below(8), 1 + get_random_u32_below(8), dl[a].cbc, i & 1);
			}
			if (!IS_ERR(c.hw))
				crypto_free_skcipher(c.hw);
			if (!IS_ERR(c.sw))
				crypto_free_skcipher(c.sw);
		}
		blk = 16;
	}
sm4ctr_only:
	if (sm4ctr)
		sm4ctr_run();
	if (gcm && sm4ctr != 2)
		gcm_run();
	if (hash && sm4ctr != 2)
		hash_run();
	pr_info("cetest: RESULT cases=%d fails=%d\n", atomic_read(&total), fails);
	return 0;
}

static void __exit cetest_exit(void)
{
}

module_init(cetest_init);
module_exit(cetest_exit);
MODULE_LICENSE("GPL");
