// SPDX-License-Identifier: GPL-2.0
/*
 * LAB ONLY, never committed into the driver: a debugfs node that runs one
 * caller-built task descriptor whose every address points into eight
 * driver-owned 16 KiB DMA-coherent slots.  Used to measure undocumented
 * engine paths (asymmetric unit, PRNG/DRBG) from userspace.
 *
 * write: struct lab_req, then fill_len[i] bytes for each slot i in order.
 * read:  struct lab_res, then all slots (LAB_SLOTS * LAB_SLOT bytes).
 */
#include <linux/debugfs.h>

#define LAB_SLOTS	8
#define LAB_SLOT	SZ_16K
#define LAB_MAGIC	0x57524543	/* "CERW" */

struct lab_sg {
	__s32 src_slot, src_off, src_len;
	__s32 dst_slot, dst_off, dst_len;
};

struct lab_req {
	__u32 magic, tlr, kind;		/* kind 0: cipher/asym task, 1: hash/rng task */
	__u32 comm, ctl2, asym, data_len;
	__s32 key_slot, iv_slot, ctr_slot;
	__u32 prefill;
	__u32 nsg;
	struct lab_sg sg[CE_SG_PER_TASK];
	__u32 fill_len[LAB_SLOTS];
};

struct lab_res {
	__s32 ret;
	__u32 err, tsr, isr;
	__u32 desc[64];			/* descriptor as it was after the run */
};

static struct {
	struct sun60i_ce *ce;
	u8 *slots;
	dma_addr_t slots_dma;
	struct lab_res res;
	struct dentry *dir;
} lab;

static dma_addr_t lab_addr(s32 slot, s32 off)
{
	return lab.slots_dma + (dma_addr_t)slot * LAB_SLOT + off;
}

static bool lab_range_ok(s32 slot, s32 off, s32 len)
{
	return slot >= 0 && slot < LAB_SLOTS && off >= 0 && len >= 0 &&
	       off + len <= LAB_SLOT;
}

static ssize_t lab_write(struct file *f, const char __user *ubuf, size_t n,
			 loff_t *ppos)
{
	struct sun60i_ce *ce = lab.ce;
	struct lab_req *r;
	size_t need = sizeof(*r);
	u8 *buf, *p;
	int i, ret;

	if (n < sizeof(*r) || n > sizeof(*r) + LAB_SLOTS * LAB_SLOT)
		return -EINVAL;
	buf = memdup_user(ubuf, n);
	if (IS_ERR(buf))
		return PTR_ERR(buf);
	r = (void *)buf;
	ret = -EINVAL;
	if (r->magic != LAB_MAGIC || r->nsg > CE_SG_PER_TASK)
		goto out;
	for (i = 0; i < LAB_SLOTS; i++) {
		if (r->fill_len[i] > LAB_SLOT)
			goto out;
		need += r->fill_len[i];
	}
	if (need != n)
		goto out;
	for (i = 0; i < r->nsg; i++) {
		struct lab_sg *s = &r->sg[i];

		if ((s->src_len && !lab_range_ok(s->src_slot, s->src_off, s->src_len)) ||
		    (s->dst_len && !lab_range_ok(s->dst_slot, s->dst_off, s->dst_len)))
			goto out;
	}
	if ((r->key_slot >= LAB_SLOTS) || (r->iv_slot >= LAB_SLOTS) ||
	    (r->ctr_slot >= LAB_SLOTS))
		goto out;

	mutex_lock(&ce->lock);
	memset(lab.slots, r->prefill & 0xff, LAB_SLOTS * LAB_SLOT);
	p = buf + sizeof(*r);
	for (i = 0; i < LAB_SLOTS; i++) {
		memcpy(lab.slots + i * LAB_SLOT, p, r->fill_len[i]);
		p += r->fill_len[i];
	}

	memset(ce->task, 0, sizeof(*ce->task));
	if (r->kind == 0) {
		struct sun60i_ce_task *t = ce->task;

		t->comm_ctl = cpu_to_le32(r->comm);
		t->sym_ctl = cpu_to_le32(r->ctl2);
		t->asym_ctl = cpu_to_le32(r->asym);
		t->data_len = cpu_to_le32(r->data_len);
		if (r->key_slot >= 0)
			sun60i_ce_addr(t->key, lab_addr(r->key_slot, 0));
		if (r->iv_slot >= 0)
			sun60i_ce_addr(t->iv, lab_addr(r->iv_slot, 0));
		if (r->ctr_slot >= 0)
			sun60i_ce_addr(t->ctr, lab_addr(r->ctr_slot, 0));
		for (i = 0; i < r->nsg; i++) {
			struct lab_sg *s = &r->sg[i];

			if (s->src_len) {
				sun60i_ce_addr(t->sg[i].src, lab_addr(s->src_slot, s->src_off));
				t->sg[i].src_len = cpu_to_le32(s->src_len);
			}
			if (s->dst_len) {
				sun60i_ce_addr(t->sg[i].dst, lab_addr(s->dst_slot, s->dst_off));
				t->sg[i].dst_len = cpu_to_le32(s->dst_len);
			}
		}
	} else {
		struct sun60i_ce_htask *t = (void *)ce->task;
		u64 dl = r->data_len;

		t->comm_ctl = cpu_to_le32(r->comm);
		t->main_cmd = cpu_to_le32(r->ctl2);
		/* The hash task's data_len field is 5 bytes wide. */
		memcpy(t->data_len, &dl, 5);
		if (r->key_slot >= 0)
			sun60i_ce_addr(t->key, lab_addr(r->key_slot, 0));
		if (r->iv_slot >= 0)
			sun60i_ce_addr(t->iv, lab_addr(r->iv_slot, 0));
		for (i = 0; i < r->nsg; i++) {
			struct lab_sg *s = &r->sg[i];

			if (s->src_len) {
				sun60i_ce_addr(t->sg[i].src, lab_addr(s->src_slot, s->src_off));
				t->sg[i].src_len = cpu_to_le32(s->src_len);
			}
			if (s->dst_len) {
				sun60i_ce_addr(t->sg[i].dst, lab_addr(s->dst_slot, s->dst_off));
				t->sg[i].dst_len = cpu_to_le32(s->dst_len);
			}
		}
	}

	if (r->prefill & 0x100)	/* flag: reset the engine right before the task */
		sun60i_ce_reset(ce);
	lab.res.ret = sun60i_ce_run(ce, r->tlr);
	lab.res.err = readl(ce->base + CE_ERR);
	lab.res.tsr = readl(ce->base + CE_TSR);
	lab.res.isr = readl(ce->base + CE_ISR);
	BUILD_BUG_ON(sizeof(*ce->task) > sizeof(lab.res.desc));
	memcpy(lab.res.desc, ce->task, sizeof(*ce->task));
	mutex_unlock(&ce->lock);
	ret = n;
out:
	kfree(buf);
	return ret;
}

static ssize_t lab_read(struct file *f, char __user *ubuf, size_t n,
			loff_t *ppos)
{
	loff_t pos = *ppos;
	size_t total = sizeof(lab.res) + LAB_SLOTS * LAB_SLOT;
	size_t done = 0;

	if (pos >= total)
		return 0;
	n = min_t(size_t, n, total - pos);
	if (pos < sizeof(lab.res)) {
		size_t c = min_t(size_t, n, sizeof(lab.res) - pos);

		if (copy_to_user(ubuf, (u8 *)&lab.res + pos, c))
			return -EFAULT;
		done = c;
		pos += c;
	}
	if (done < n) {
		size_t c = n - done;

		if (copy_to_user(ubuf + done, lab.slots + (pos - sizeof(lab.res)), c))
			return -EFAULT;
		done += c;
		pos += c;
	}
	*ppos = pos;
	return done;
}

static const struct file_operations lab_fops = {
	.owner = THIS_MODULE,
	.write = lab_write,
	.read = lab_read,
	.llseek = default_llseek,
};

static void lab_init(struct sun60i_ce *ce)
{
	lab.ce = ce;
	lab.slots = dmam_alloc_coherent(ce->dev, LAB_SLOTS * LAB_SLOT,
					&lab.slots_dma, GFP_KERNEL);
	if (!lab.slots)
		return;
	lab.dir = debugfs_create_dir("sun60i-ce-lab", NULL);
	debugfs_create_file("raw", 0600, lab.dir, NULL, &lab_fops);
	dev_warn(ce->dev, "LAB raw task interface enabled\n");
}

static void lab_exit(void)
{
	debugfs_remove_recursive(lab.dir);
}
