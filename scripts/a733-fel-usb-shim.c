// SPDX-License-Identifier: GPL-2.0+
/*
 * Stand-in for the libusb calls of sunxi-fel, so that the unmodified tool can
 * talk to emulate-a733-fel.py through two pipes. Loaded with LD_PRELOAD.
 *
 * To the emulator: 'O' or 'I', a 32-bit length, and for 'O' the data.
 * From the emulator, for 'I' only: exactly that many bytes.
 */
#include <libusb-1.0/libusb.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

static int fd_of(const char *name)
{
	const char *v = getenv(name);

	if (!v) {
		fprintf(stderr, "shim: %s is not set\n", name);
		exit(99);
	}
	return atoi(v);
}

static int all(int fd, unsigned char *p, size_t n, int writing)
{
	while (n) {
		ssize_t r = writing ? write(fd, p, n) : read(fd, p, n);

		if (r <= 0)
			return -1;
		p += r;
		n -= r;
	}
	return 0;
}

int libusb_bulk_transfer(libusb_device_handle *h, unsigned char ep,
			 unsigned char *data, int length, int *done,
			 unsigned int timeout)
{
	int out = fd_of("FEL_SHIM_OUT"), in = fd_of("FEL_SHIM_IN");
	unsigned char head[5] = { ep & 0x80 ? 'I' : 'O' };
	uint32_t n = length;

	/* Little-endian, as serve() in emulate-a733-fel.py reads it. */
	for (int i = 0; i < 4; i++)
		head[1 + i] = n >> (8 * i);
	if (all(out, head, 5, 1) ||
	    all(ep & 0x80 ? in : out, data, length, !(ep & 0x80)))
		return LIBUSB_ERROR_TIMEOUT;
	*done = length;
	return 0;
}

/* Bulk endpoints the tool sees: 0x81 IN and 0x01 OUT. */
static struct libusb_endpoint_descriptor eps[2] = {
	{ .bEndpointAddress = 0x81, .bmAttributes = LIBUSB_TRANSFER_TYPE_BULK },
	{ .bEndpointAddress = 0x01, .bmAttributes = LIBUSB_TRANSFER_TYPE_BULK },
};
static struct libusb_interface_descriptor setting = { .bNumEndpoints = 2, .endpoint = eps };
static struct libusb_interface iface = { .altsetting = &setting, .num_altsetting = 1 };
static struct libusb_config_descriptor config = { .bNumInterfaces = 1, .interface = &iface };
/* The shim never dereferences these handles, so one static object serves. */
static int dummy;

int libusb_init(libusb_context **c) { return 0; }
void libusb_exit(libusb_context *c) { }
libusb_device_handle *libusb_open_device_with_vid_pid(libusb_context *c, uint16_t v, uint16_t p)
{
	return (libusb_device_handle *)&dummy;
}
libusb_device *libusb_get_device(libusb_device_handle *h) { return (libusb_device *)&dummy; }
int libusb_claim_interface(libusb_device_handle *h, int i) { return 0; }
int libusb_release_interface(libusb_device_handle *h, int i) { return 0; }
int libusb_detach_kernel_driver(libusb_device_handle *h, int i) { return 0; }
int libusb_attach_kernel_driver(libusb_device_handle *h, int i) { return 0; }
void libusb_close(libusb_device_handle *h) { }
int libusb_get_active_config_descriptor(libusb_device *d, struct libusb_config_descriptor **c)
{
	*c = &config;
	return 0;
}
void libusb_free_config_descriptor(struct libusb_config_descriptor *c) { }
