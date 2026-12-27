// SPDX-License-Identifier: GPL-2.0-only
/*
 * Allwinner A733 XuanTie E902 (RV32EMC) bare-metal VirtIO RPMsg firmware.
 *
 * Exposes:
 *  - RemoteProc trace0 log buffer in SRAM A2
 *  - VirtIO RPMsg "rpmsg-tty" service over dual-bank hardware msgbox
 *    (R_MSGBOX 0x07094000 RX, CPUX_MSGBOX 0x03004000 TX)
 *  - Interactive commands on /dev/ttyRPMSG0: ping, info, add, mul, echo, help
 */

#include <stddef.h>
#include <stdint.h>

extern uint32_t e902_read_misa(void);
extern uint32_t e902_read_mvendorid(void);
extern uint32_t e902_read_marchid(void);
extern uint32_t e902_read_mimpid(void);
extern uint32_t e902_read_mcycle(void);
extern uint32_t e902_read_mhcr(void);

#define TRACE_BUF_SIZE		4096U
#define VRING_NUM		16U
#define VRING_ALIGN		16U

#define RSC_TRACE		2U
#define RSC_VDEV		3U
#define VIRTIO_ID_RPMSG		7U
#define VIRTIO_RPMSG_F_NS	(1U << 0)
#define VIRTIO_CONFIG_S_DRIVER_OK 0x04U
#define FW_RSC_ADDR_ANY		0xffffffffU

#define RPMSG_NS_ADDR		53U
#define RPMSG_NS_CREATE		0U
#define RPMSG_E902_TTY_ADDR	0x400U
#define RPMSG_NAME_SIZE		32U
#define RPMSG_MAX_PAYLOAD	496U

/* Dual-bank A733 message box (verified against BL31 and scp.fex) */
#define R_MBOX_BASE		0x07094000U
#define CPUX_MBOX_BASE		0x03004000U
#define MBOX_RD_IRQ_EN		0x20U
#define MBOX_RD_IRQ_STA		0x24U
#define MBOX_MSG_STA(ch)	(0x60U + 4U * (ch))
#define MBOX_MSG_FIFO(ch)	(0x70U + 4U * (ch))
#define MBOX_CHAN		0U
#define MBOX_FIFO_MAX		8U

#define MMIO32(addr)		(*(volatile uint32_t *)(uintptr_t)(addr))
#define FENCE()			__asm__ volatile("fence rw, rw" ::: "memory")

/*
 * SRAM A2 is 0x00044000..0x00073fff on the A733 bus. The E902 sees the same
 * bytes at 0x40004000, so addresses from Linux are offset by 0x3ffc0000.
 */
static inline uintptr_t host_addr_to_e902(uint32_t addr)
{
	if (addr >= 0x00044000U && addr < 0x00074000U)
		return (uintptr_t)(addr + 0x3ffc0000U);
	return (uintptr_t)addr;
}

struct __attribute__((packed)) fw_rsc_hdr {
	uint32_t type;
};

struct __attribute__((packed)) fw_rsc_trace {
	uint32_t da;
	uint32_t len;
	uint32_t reserved;
	uint8_t name[32];
};

struct __attribute__((packed)) fw_rsc_vdev_vring {
	uint32_t da;
	uint32_t align;
	uint32_t num;
	uint32_t notifyid;
	uint32_t pa;
};

struct __attribute__((packed)) fw_rsc_vdev {
	uint32_t id;
	uint32_t notifyid;
	uint32_t dfeatures;
	uint32_t gfeatures;
	uint32_t config_len;
	uint8_t status;
	uint8_t num_of_vrings;
	uint8_t reserved[2];
	struct fw_rsc_vdev_vring vring[2];
};

struct __attribute__((packed)) e902_resource_table {
	uint32_t ver;
	uint32_t num;
	uint32_t reserved[2];
	uint32_t offset[2];
	struct fw_rsc_hdr trace_hdr;
	struct fw_rsc_trace trace;
	struct fw_rsc_hdr vdev_hdr;
	struct fw_rsc_vdev vdev;
};

struct vring_desc {
	uint64_t addr;
	uint32_t len;
	uint16_t flags;
	uint16_t next;
};

struct vring_avail {
	uint16_t flags;
	uint16_t idx;
	uint16_t ring[VRING_NUM];
	uint16_t used_event;
};

struct vring_used_elem {
	uint32_t id;
	uint32_t len;
};

struct vring_used {
	uint16_t flags;
	uint16_t idx;
	struct vring_used_elem ring[VRING_NUM];
	uint16_t avail_event;
};

struct vring_view {
	volatile struct vring_desc *desc;
	volatile struct vring_avail *avail;
	volatile struct vring_used *used;
	uint16_t last_avail;
	uint16_t used_idx;
	uint32_t notifyid;
};

struct __attribute__((packed)) rpmsg_hdr {
	uint32_t src;
	uint32_t dst;
	uint32_t reserved;
	uint16_t len;
	uint16_t flags;
	uint8_t data[];
};

struct __attribute__((packed)) rpmsg_ns_msg {
	char name[RPMSG_NAME_SIZE];
	uint32_t addr;
	uint32_t flags;
};

/* Linux reads this buffer through debugfs trace0 (see RSC_TRACE below). */
static char trace_buf[TRACE_BUF_SIZE] __attribute__((section(".trace_buffer"), aligned(16)));
static uint32_t trace_pos;

/*
 * Linux remoteproc reads this table from the firmware image. The vring
 * addresses are FW_RSC_ADDR_ANY, so Linux picks them (vring0 was 0x40014000).
 */
struct e902_resource_table resource_table
	__attribute__((section(".resource_table"), used)) = {
	.ver = 1,
	.num = 2,
	.reserved = { 0, 0 },
	.offset = {
		offsetof(struct e902_resource_table, trace_hdr),
		offsetof(struct e902_resource_table, vdev_hdr),
	},
	.trace_hdr = { .type = RSC_TRACE },
	.trace = {
		.da = (uint32_t)(uintptr_t)trace_buf,
		.len = TRACE_BUF_SIZE,
		.reserved = 0,
		.name = "e902-trace0",
	},
	.vdev_hdr = { .type = RSC_VDEV },
	.vdev = {
		.id = VIRTIO_ID_RPMSG,
		.notifyid = 0,
		.dfeatures = VIRTIO_RPMSG_F_NS,
		.gfeatures = 0,
		.config_len = 0,
		.status = 0,
		.num_of_vrings = 2,
		.reserved = { 0, 0 },
		.vring = {
			{
				.da = FW_RSC_ADDR_ANY,
				.align = VRING_ALIGN,
				.num = VRING_NUM,
				.notifyid = 0,
				.pa = 0,
			},
			{
				.da = FW_RSC_ADDR_ANY,
				.align = VRING_ALIGN,
				.num = VRING_NUM,
				.notifyid = 1,
				.pa = 0,
			},
		},
	},
};

static void *e902_memcpy(void *dst, const void *src, size_t n)
{
	uint8_t *d = (uint8_t *)dst;
	const uint8_t *s = (const uint8_t *)src;

	while (n--)
		*d++ = *s++;
	return dst;
}

static void *e902_memset(void *dst, int c, size_t n)
{
	uint8_t *d = (uint8_t *)dst;

	while (n--)
		*d++ = (uint8_t)c;
	return dst;
}

static size_t e902_strlen(const char *s)
{
	size_t n = 0;

	while (s[n])
		n++;
	return n;
}

static int e902_strncmp(const char *a, const char *b, size_t n)
{
	while (n--) {
		if (*a != *b || !*a)
			return (unsigned char)*a - (unsigned char)*b;
		a++;
		b++;
	}
	return 0;
}

static void trace_putc(char c)
{
	if (trace_pos + 1U < TRACE_BUF_SIZE) {
		trace_buf[trace_pos++] = c;
		trace_buf[trace_pos] = '\0';
	}
}

static void trace_puts(const char *s)
{
	while (*s)
		trace_putc(*s++);
	FENCE();
}

static size_t append_str(char *buf, size_t pos, size_t cap, const char *s)
{
	while (*s && pos + 1U < cap)
		buf[pos++] = *s++;
	buf[pos] = '\0';
	return pos;
}

static size_t append_hex32(char *buf, size_t pos, size_t cap, uint32_t v)
{
	static const char hex[] = "0123456789abcdef";
	int shift;

	pos = append_str(buf, pos, cap, "0x");
	for (shift = 28; shift >= 0; shift -= 4) {
		if (pos + 1U < cap)
			buf[pos++] = hex[(v >> shift) & 0xfU];
	}
	buf[pos] = '\0';
	return pos;
}

static size_t append_u32(char *buf, size_t pos, size_t cap, uint32_t v)
{
	char tmp[12];
	int i = 0;

	if (v == 0)
		return append_str(buf, pos, cap, "0");
	while (v && i < 11) {
		tmp[i++] = (char)('0' + (v % 10U));
		v /= 10U;
	}
	while (i-- > 0 && pos + 1U < cap)
		buf[pos++] = tmp[i];
	buf[pos] = '\0';
	return pos;
}

static size_t append_i32(char *buf, size_t pos, size_t cap, int32_t v)
{
	if (v < 0) {
		pos = append_str(buf, pos, cap, "-");
		return append_u32(buf, pos, cap, (uint32_t)(-(int64_t)v));
	}
	return append_u32(buf, pos, cap, (uint32_t)v);
}

static int parse_i32(const char **p, int32_t *out)
{
	const char *s = *p;
	int neg = 0;
	int32_t val = 0;
	int digits = 0;

	while (*s == ' ' || *s == '\t')
		s++;
	if (*s == '-') {
		neg = 1;
		s++;
	} else if (*s == '+') {
		s++;
	}
	while (*s >= '0' && *s <= '9') {
		val = val * 10 + (*s - '0');
		s++;
		digits++;
	}
	if (!digits)
		return -1;
	*out = neg ? -val : val;
	*p = s;
	return 0;
}

static void mbox_init(void)
{
	MMIO32(R_MBOX_BASE + MBOX_RD_IRQ_EN) = 0;
	while ((MMIO32(R_MBOX_BASE + MBOX_MSG_STA(MBOX_CHAN)) & 0xfU) > 0U)
		(void)MMIO32(R_MBOX_BASE + MBOX_MSG_FIFO(MBOX_CHAN));
	MMIO32(R_MBOX_BASE + MBOX_RD_IRQ_STA) = 0xffffffffU;
	FENCE();
}

static void mbox_drain_rx(void)
{
	/* Empty the FIFO, then clear its RX bit, as sun60i-msgbox.c does. */
	while ((MMIO32(R_MBOX_BASE + MBOX_MSG_STA(MBOX_CHAN)) & 0xfU) > 0U)
		(void)MMIO32(R_MBOX_BASE + MBOX_MSG_FIFO(MBOX_CHAN));
	MMIO32(R_MBOX_BASE + MBOX_RD_IRQ_STA) = (1U << (MBOX_CHAN * 2U));
}

static void mbox_kick_host(uint32_t vqid)
{
	/* Each channel FIFO holds 8 words (MBOX_FIFO_MAX). Wait for room. */
	while ((MMIO32(CPUX_MBOX_BASE + MBOX_MSG_STA(MBOX_CHAN)) & 0xfU) >= MBOX_FIFO_MAX)
		;
	FENCE();
	MMIO32(CPUX_MBOX_BASE + MBOX_MSG_FIFO(MBOX_CHAN)) = vqid;
	FENCE();
}

static void vring_setup(struct vring_view *vr, uint32_t da, uint32_t notifyid)
{
	uintptr_t base = (uintptr_t)da;
	uintptr_t avail_addr = base + VRING_NUM * sizeof(struct vring_desc);
	uintptr_t avail_end = avail_addr + 4U + VRING_NUM * 2U + 2U;
	uintptr_t used_addr = (avail_end + VRING_ALIGN - 1U) & ~(uintptr_t)(VRING_ALIGN - 1U);

	vr->desc = (volatile struct vring_desc *)base;
	vr->avail = (volatile struct vring_avail *)avail_addr;
	vr->used = (volatile struct vring_used *)used_addr;
	vr->last_avail = 0;
	vr->used_idx = 0;
	vr->notifyid = notifyid;
}

static int rpmsg_send(struct vring_view *tx_vr, uint32_t src, uint32_t dst,
		      const void *payload, uint16_t len)
{
	uint16_t desc_idx;
	uint16_t used_slot;
	struct rpmsg_hdr *hdr;
	uint32_t max_len;
	uint32_t spin = 0;

	if (len > RPMSG_MAX_PAYLOAD)
		len = RPMSG_MAX_PAYLOAD;

	while (tx_vr->avail->idx == tx_vr->last_avail) {
		if (++spin > 2000000U)
			return -1;
	}
	FENCE();

	desc_idx = tx_vr->avail->ring[tx_vr->last_avail & (VRING_NUM - 1U)];
	max_len = tx_vr->desc[desc_idx].len;
	if (max_len < sizeof(struct rpmsg_hdr) + len)
		return -1;

	hdr = (struct rpmsg_hdr *)host_addr_to_e902((uint32_t)tx_vr->desc[desc_idx].addr);
	hdr->src = src;
	hdr->dst = dst;
	hdr->reserved = 0;
	hdr->len = len;
	hdr->flags = 0;
	e902_memcpy(hdr->data, payload, len);
	FENCE();

	used_slot = tx_vr->used_idx & (VRING_NUM - 1U);
	tx_vr->used->ring[used_slot].id = desc_idx;
	tx_vr->used->ring[used_slot].len = sizeof(struct rpmsg_hdr) + len;
	FENCE();

	tx_vr->used_idx++;
	tx_vr->used->idx = tx_vr->used_idx;
	tx_vr->last_avail++;
	FENCE();

	mbox_kick_host(tx_vr->notifyid);
	return 0;
}

static uint32_t g_misa, g_mvendorid, g_marchid, g_mimpid, g_mhcr;
static uint32_t g_msg_count, g_ping_seq;

static void handle_tty_message(struct vring_view *tx_vr, uint32_t host_src,
			       const uint8_t *data, uint16_t len)
{
	char cmd[256];
	char reply[256];
	size_t n = len < sizeof(cmd) - 1U ? len : sizeof(cmd) - 1U;
	size_t pos = 0;

	e902_memcpy(cmd, data, n);
	cmd[n] = '\0';
	while (n > 0 && (cmd[n - 1] == '\r' || cmd[n - 1] == '\n'))
		cmd[--n] = '\0';

	g_msg_count++;

	if (n == 0) {
		pos = append_str(reply, pos, sizeof(reply), "ok\n");
	} else if (e902_strncmp(cmd, "ping", 4) == 0 && (n == 4 || cmd[4] == ' ')) {
		g_ping_seq++;
		pos = append_str(reply, pos, sizeof(reply), "pong ");
		pos = append_u32(reply, pos, sizeof(reply), g_ping_seq);
		pos = append_str(reply, pos, sizeof(reply), " cycles=");
		pos = append_u32(reply, pos, sizeof(reply), e902_read_mcycle());
		pos = append_str(reply, pos, sizeof(reply), "\n");
	} else if (e902_strncmp(cmd, "info", 4) == 0 && n == 4) {
		pos = append_str(reply, pos, sizeof(reply), "A733-E902 RV32EMC misa=");
		pos = append_hex32(reply, pos, sizeof(reply), g_misa);
		pos = append_str(reply, pos, sizeof(reply), " mvendorid=");
		pos = append_hex32(reply, pos, sizeof(reply), g_mvendorid);
		pos = append_str(reply, pos, sizeof(reply), " marchid=");
		pos = append_hex32(reply, pos, sizeof(reply), g_marchid);
		pos = append_str(reply, pos, sizeof(reply), " mimpid=");
		pos = append_hex32(reply, pos, sizeof(reply), g_mimpid);
		pos = append_str(reply, pos, sizeof(reply), " mhcr=");
		pos = append_hex32(reply, pos, sizeof(reply), g_mhcr);
		pos = append_str(reply, pos, sizeof(reply), " msgs=");
		pos = append_u32(reply, pos, sizeof(reply), g_msg_count);
		pos = append_str(reply, pos, sizeof(reply), " cycles=");
		pos = append_u32(reply, pos, sizeof(reply), e902_read_mcycle());
		pos = append_str(reply, pos, sizeof(reply), "\n");
	} else if (e902_strncmp(cmd, "add ", 4) == 0) {
		const char *p = cmd + 4;
		int32_t a = 0, b = 0;

		if (parse_i32(&p, &a) == 0 && parse_i32(&p, &b) == 0) {
			pos = append_str(reply, pos, sizeof(reply), "sum=");
			pos = append_i32(reply, pos, sizeof(reply), a + b);
			pos = append_str(reply, pos, sizeof(reply), "\n");
		} else {
			pos = append_str(reply, pos, sizeof(reply), "err: usage add <a> <b>\n");
		}
	} else if (e902_strncmp(cmd, "mul ", 4) == 0) {
		const char *p = cmd + 4;
		int32_t a = 0, b = 0;

		if (parse_i32(&p, &a) == 0 && parse_i32(&p, &b) == 0) {
			pos = append_str(reply, pos, sizeof(reply), "prod=");
			pos = append_i32(reply, pos, sizeof(reply), a * b);
			pos = append_str(reply, pos, sizeof(reply), "\n");
		} else {
			pos = append_str(reply, pos, sizeof(reply), "err: usage mul <a> <b>\n");
		}
	} else if (e902_strncmp(cmd, "echo ", 5) == 0) {
		pos = append_str(reply, pos, sizeof(reply), cmd + 5);
		pos = append_str(reply, pos, sizeof(reply), "\n");
	} else if (e902_strncmp(cmd, "help", 4) == 0 && n == 4) {
		pos = append_str(reply, pos, sizeof(reply),
				 "commands: ping info add <a> <b> mul <a> <b> echo <msg>\n");
	} else {
		pos = append_str(reply, pos, sizeof(reply), "e902[");
		pos = append_u32(reply, pos, sizeof(reply), g_msg_count);
		pos = append_str(reply, pos, sizeof(reply), "]: ");
		pos = append_str(reply, pos, sizeof(reply), cmd);
		pos = append_str(reply, pos, sizeof(reply), "\n");
	}

	(void)rpmsg_send(tx_vr, RPMSG_E902_TTY_ADDR, host_src, reply, (uint16_t)pos);
}

void e902_main(void)
{
	volatile struct fw_rsc_vdev *vdev =
		(volatile struct fw_rsc_vdev *)&resource_table.vdev;
	struct vring_view tx_vr, rx_vr;
	struct rpmsg_ns_msg nsm;
	char line[192];
	size_t pos;

	g_misa = e902_read_misa();
	g_mvendorid = e902_read_mvendorid();
	g_marchid = e902_read_marchid();
	g_mimpid = e902_read_mimpid();
	g_mhcr = e902_read_mhcr();

	mbox_init();

	pos = 0;
	pos = append_str(line, pos, sizeof(line), "[E902] boot ok misa=");
	pos = append_hex32(line, pos, sizeof(line), g_misa);
	pos = append_str(line, pos, sizeof(line), " mvendorid=");
	pos = append_hex32(line, pos, sizeof(line), g_mvendorid);
	pos = append_str(line, pos, sizeof(line), " marchid=");
	pos = append_hex32(line, pos, sizeof(line), g_marchid);
	pos = append_str(line, pos, sizeof(line), " mimpid=");
	pos = append_hex32(line, pos, sizeof(line), g_mimpid);
	pos = append_str(line, pos, sizeof(line), " mhcr=");
	pos = append_hex32(line, pos, sizeof(line), g_mhcr);
	pos = append_str(line, pos, sizeof(line), "\n");
	trace_puts(line);

	/* Wait for Linux remoteproc + virtio_rpmsg_bus DRIVER_OK */
	while ((vdev->status & VIRTIO_CONFIG_S_DRIVER_OK) == 0U)
		FENCE();
	FENCE();

	vring_setup(&tx_vr, vdev->vring[0].da, vdev->vring[0].notifyid);
	vring_setup(&rx_vr, vdev->vring[1].da, vdev->vring[1].notifyid);

	pos = 0;
	pos = append_str(line, pos, sizeof(line), "[E902] DRIVER_OK vring0=");
	pos = append_hex32(line, pos, sizeof(line), vdev->vring[0].da);
	pos = append_str(line, pos, sizeof(line), " vring1=");
	pos = append_hex32(line, pos, sizeof(line), vdev->vring[1].da);
	pos = append_str(line, pos, sizeof(line), " gfeatures=");
	pos = append_hex32(line, pos, sizeof(line), vdev->gfeatures);
	pos = append_str(line, pos, sizeof(line), "\n");
	trace_puts(line);

	/* Announce "rpmsg-tty" service to Linux Name Service (endpoint 53) */
	e902_memset(&nsm, 0, sizeof(nsm));
	e902_memcpy(nsm.name, "rpmsg-tty", e902_strlen("rpmsg-tty"));
	nsm.addr = RPMSG_E902_TTY_ADDR;
	nsm.flags = RPMSG_NS_CREATE;

	if (rpmsg_send(&tx_vr, RPMSG_E902_TTY_ADDR, RPMSG_NS_ADDR,
		       &nsm, sizeof(nsm)) == 0)
		trace_puts("[E902] announced rpmsg-tty on ept 0x400\n");
	else
		trace_puts("[E902] failed to announce rpmsg-tty\n");

	/* Main RX loop: drain msgbox kicks and service vring1 messages */
	for (;;) {
		mbox_drain_rx();
		while (rx_vr.avail->idx != rx_vr.last_avail) {
			uint16_t desc_idx;
			uint16_t used_slot;
			uint32_t rx_src, rx_dst;
			uint16_t rx_len;
			uint8_t local_buf[256];
			const struct rpmsg_hdr *hdr;

			FENCE();
			desc_idx = rx_vr.avail->ring[rx_vr.last_avail & (VRING_NUM - 1U)];
			hdr = (const struct rpmsg_hdr *)host_addr_to_e902((uint32_t)rx_vr.desc[desc_idx].addr);
			rx_src = hdr->src;
			rx_dst = hdr->dst;
			rx_len = hdr->len;
			/* Payloads over 256 bytes are truncated. */
			if (rx_len > sizeof(local_buf))
				rx_len = sizeof(local_buf);
			e902_memcpy(local_buf, hdr->data, rx_len);
			FENCE();

			used_slot = rx_vr.used_idx & (VRING_NUM - 1U);
			rx_vr.used->ring[used_slot].id = desc_idx;
			rx_vr.used->ring[used_slot].len = sizeof(struct rpmsg_hdr) + hdr->len;
			FENCE();

			rx_vr.used_idx++;
			rx_vr.used->idx = rx_vr.used_idx;
			rx_vr.last_avail++;
			FENCE();

			mbox_kick_host(rx_vr.notifyid);

			if (rx_dst == RPMSG_E902_TTY_ADDR)
				handle_tty_message(&tx_vr, rx_src, local_buf, rx_len);
		}
	}
}
