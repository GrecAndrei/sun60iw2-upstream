// SPDX-License-Identifier: MIT
/*
 * Send the screen as H.264 to standard output.
 *
 * The compositor draws right into the encoder's own buffers, so the CPU never
 * touches the pixels. A frame is only sent when something on the screen moved.
 */
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <linux/videodev2.h>
#include <wayland-client.h>
#include "wlr-screencopy-unstable-v1.h"
#include "linux-dmabuf-v1.h"

#define PICTURES	3
#define PACKETS		4
#define FOURCC_XRGB8888	0x34325258
#define FOURCC_ARGB8888	0x34325241

struct picture {
	struct wl_buffer *buffer;
	int fd;
	bool busy;
};

static struct wl_output *output;
static struct zwlr_screencopy_manager_v1 *screencopy;
static struct zwp_linux_dmabuf_v1 *dmabuf;
static struct zwlr_screencopy_frame_v1 *frame;
static struct wl_display *display;

static struct picture pictures[PICTURES];
static void *packets[PACKETS];
static int current = -1;
static int enc = -1;
static uint32_t format, width, height;
static bool copied;
static int bitrate = 15000000;
static unsigned long frames, bytes;
static volatile sig_atomic_t stop;

static void die(const char *what)
{
	fprintf(stderr, "a733-cast: %s: %s\n", what, strerror(errno));
	exit(1);
}

static void enc_ioctl(unsigned long request, void *arg, const char *what)
{
	if (ioctl(enc, request, arg) < 0)
		die(what);
}

static int64_t now_us(void)
{
	struct timespec t;

	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec * 1000000LL + t.tv_nsec / 1000;
}

static void encoder_open(void)
{
	char path[32];

	for (int i = 0; i < 16; i++) {
		struct v4l2_capability cap;

		snprintf(path, sizeof(path), "/dev/video%d", i);
		enc = open(path, O_RDWR | O_NONBLOCK | O_CLOEXEC);
		if (enc < 0)
			continue;
		if (!ioctl(enc, VIDIOC_QUERYCAP, &cap) &&
		    !strcmp((char *)cap.driver, "cedrus-enc"))
			return;
		close(enc);
	}
	errno = ENODEV;
	die("no encoder");
}

static void control(uint32_t id, int value)
{
	struct v4l2_control ctrl = { .id = id, .value = value };

	enc_ioctl(VIDIOC_S_CTRL, &ctrl, "set control");
}

static void encoder_start(void)
{
	struct v4l2_format in = { .type = V4L2_BUF_TYPE_VIDEO_OUTPUT };
	struct v4l2_format out = { .type = V4L2_BUF_TYPE_VIDEO_CAPTURE };
	struct v4l2_requestbuffers req = { .memory = V4L2_MEMORY_MMAP };
	struct v4l2_streamparm parm = { .type = V4L2_BUF_TYPE_VIDEO_OUTPUT };

	encoder_open();

	in.fmt.pix.width = width;
	in.fmt.pix.height = height;
	in.fmt.pix.pixelformat = V4L2_PIX_FMT_XBGR32;
	enc_ioctl(VIDIOC_S_FMT, &in, "picture format");
	out.fmt.pix.width = width;
	out.fmt.pix.height = height;
	out.fmt.pix.pixelformat = V4L2_PIX_FMT_H264;
	enc_ioctl(VIDIOC_S_FMT, &out, "video format");
	if (in.fmt.pix.width != width || in.fmt.pix.height != height) {
		errno = EINVAL;
		die("screen size");
	}

	parm.parm.output.timeperframe = (struct v4l2_fract){ 1, 60 };
	enc_ioctl(VIDIOC_S_PARM, &parm, "frame rate");
	control(V4L2_CID_MPEG_VIDEO_FRAME_RC_ENABLE, 1);
	control(V4L2_CID_MPEG_VIDEO_BITRATE, bitrate);
	control(V4L2_CID_MPEG_VIDEO_GOP_SIZE, 120);
	control(V4L2_CID_MPEG_VIDEO_H264_LEVEL, V4L2_MPEG_VIDEO_H264_LEVEL_4_2);

	req.type = V4L2_BUF_TYPE_VIDEO_OUTPUT;
	req.count = PICTURES;
	enc_ioctl(VIDIOC_REQBUFS, &req, "picture buffers");
	for (int i = 0; i < PICTURES; i++) {
		struct v4l2_exportbuffer exp = {
			.type = V4L2_BUF_TYPE_VIDEO_OUTPUT,
			.index = i,
			.flags = O_RDWR | O_CLOEXEC,
		};
		struct zwp_linux_buffer_params_v1 *params;

		enc_ioctl(VIDIOC_EXPBUF, &exp, "export picture");
		pictures[i].fd = exp.fd;
		params = zwp_linux_dmabuf_v1_create_params(dmabuf);
		zwp_linux_buffer_params_v1_add(params, exp.fd, 0, 0,
					       in.fmt.pix.bytesperline, 0, 0);
		pictures[i].buffer =
			zwp_linux_buffer_params_v1_create_immed(params, width,
								height, format, 0);
		zwp_linux_buffer_params_v1_destroy(params);
	}

	req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	req.count = PACKETS;
	enc_ioctl(VIDIOC_REQBUFS, &req, "video buffers");
	for (int i = 0; i < PACKETS; i++) {
		struct v4l2_buffer buf = {
			.type = V4L2_BUF_TYPE_VIDEO_CAPTURE,
			.memory = V4L2_MEMORY_MMAP,
			.index = i,
		};

		enc_ioctl(VIDIOC_QUERYBUF, &buf, "query video buffer");
		packets[i] = mmap(NULL, buf.length, PROT_READ, MAP_SHARED, enc,
				  buf.m.offset);
		if (packets[i] == MAP_FAILED)
			die("map video buffer");
		enc_ioctl(VIDIOC_QBUF, &buf, "queue video buffer");
	}

	enc_ioctl(VIDIOC_STREAMON, &in.type, "start");
	enc_ioctl(VIDIOC_STREAMON, &out.type, "start");
}

static void encode(int index)
{
	struct v4l2_buffer buf = {
		.type = V4L2_BUF_TYPE_VIDEO_OUTPUT,
		.memory = V4L2_MEMORY_MMAP,
		.index = index,
		.bytesused = width * height * 4,
	};
	struct pollfd drawn = { .fd = pictures[index].fd, .events = POLLIN };
	int64_t t = now_us();

	/* The compositor answers before the graphics chip is done drawing */
	if (poll(&drawn, 1, 1000) != 1)
		fprintf(stderr, "a733-cast: the picture took too long\n");

	buf.timestamp.tv_sec = t / 1000000;
	buf.timestamp.tv_usec = t % 1000000;
	enc_ioctl(VIDIOC_QBUF, &buf, "queue picture");
}

static bool write_all(const void *data, size_t left)
{
	const char *p = data;

	while (left) {
		ssize_t n = write(STDOUT_FILENO, p, left);

		if (n < 0 && errno == EINTR && !stop)
			continue;
		if (n < 0)
			return false;
		p += n;
		left -= n;
	}
	return true;
}

/* Write out finished video and take back the pictures the encoder is done with */
static void encoder_collect(void)
{
	/*
	 * A player only knows that a frame is complete when the next one
	 * starts, which may take long on a still screen. This delimiter is the
	 * start of the next frame.
	 */
	static const uint8_t delimiter[] = { 0, 0, 0, 1, 9, 0xf0 };
	struct v4l2_buffer buf = {
		.type = V4L2_BUF_TYPE_VIDEO_CAPTURE,
		.memory = V4L2_MEMORY_MMAP,
	};

	while (!ioctl(enc, VIDIOC_DQBUF, &buf)) {
		if (!write_all(packets[buf.index], buf.bytesused) ||
		    !write_all(delimiter, sizeof(delimiter))) {
			stop = 1;
			return;
		}
		frames++;
		bytes += buf.bytesused;
		enc_ioctl(VIDIOC_QBUF, &buf, "queue video buffer");
	}

	buf.type = V4L2_BUF_TYPE_VIDEO_OUTPUT;
	while (!ioctl(enc, VIDIOC_DQBUF, &buf))
		pictures[buf.index].busy = false;
}

static void frame_shm(void *data, struct zwlr_screencopy_frame_v1 *f,
		      uint32_t fmt, uint32_t w, uint32_t h, uint32_t stride)
{
}

static void frame_dmabuf(void *data, struct zwlr_screencopy_frame_v1 *f,
			 uint32_t fmt, uint32_t w, uint32_t h)
{
	if (enc >= 0 && (w != width || h != height || fmt != format)) {
		fprintf(stderr, "a733-cast: the screen mode changed\n");
		exit(2);
	}
	if (fmt != FOURCC_XRGB8888 && fmt != FOURCC_ARGB8888) {
		fprintf(stderr, "a733-cast: unknown screen format %08x\n", fmt);
		exit(1);
	}
	format = fmt;
	width = w;
	height = h;
}

static void frame_buffer_done(void *data, struct zwlr_screencopy_frame_v1 *f)
{
	if (!width) {
		fprintf(stderr, "a733-cast: the compositor offers no GPU copy\n");
		exit(1);
	}
	if (enc < 0)
		encoder_start();
	zwlr_screencopy_frame_v1_copy_with_damage(f, pictures[current].buffer);
}

static void frame_flags(void *data, struct zwlr_screencopy_frame_v1 *f,
			uint32_t flags)
{
}

static void frame_damage(void *data, struct zwlr_screencopy_frame_v1 *f,
			 uint32_t x, uint32_t y, uint32_t w, uint32_t h)
{
}

static void frame_ready(void *data, struct zwlr_screencopy_frame_v1 *f,
			uint32_t hi, uint32_t lo, uint32_t nsec)
{
	copied = true;
}

static void frame_failed(void *data, struct zwlr_screencopy_frame_v1 *f)
{
	fprintf(stderr, "a733-cast: the compositor could not copy the screen\n");
	exit(1);
}

static const struct zwlr_screencopy_frame_v1_listener frame_listener = {
	.buffer		= frame_shm,
	.flags		= frame_flags,
	.ready		= frame_ready,
	.failed		= frame_failed,
	.damage		= frame_damage,
	.linux_dmabuf	= frame_dmabuf,
	.buffer_done	= frame_buffer_done,
};

static bool encoding(void)
{
	for (int i = 0; i < PICTURES; i++)
		if (pictures[i].busy && !(frame && i == current))
			return true;
	return false;
}

static void capture_next(void)
{
	if (frame)
		return;
	for (int i = 0; i < PICTURES; i++) {
		if (pictures[i].busy)
			continue;
		pictures[i].busy = true;
		current = i;
		frame = zwlr_screencopy_manager_v1_capture_output(screencopy, 1,
								  output);
		zwlr_screencopy_frame_v1_add_listener(frame, &frame_listener,
						      NULL);
		return;
	}
}

static void global_add(void *data, struct wl_registry *registry, uint32_t name,
		       const char *interface, uint32_t version)
{
	if (!strcmp(interface, wl_output_interface.name) && !output)
		output = wl_registry_bind(registry, name, &wl_output_interface, 1);
	else if (!strcmp(interface, zwlr_screencopy_manager_v1_interface.name) &&
		 version >= 3)
		screencopy = wl_registry_bind(registry, name,
					      &zwlr_screencopy_manager_v1_interface, 3);
	else if (!strcmp(interface, zwp_linux_dmabuf_v1_interface.name) &&
		 version >= 3)
		dmabuf = wl_registry_bind(registry, name,
					  &zwp_linux_dmabuf_v1_interface, 3);
}

static void global_remove(void *data, struct wl_registry *registry, uint32_t name)
{
}

static const struct wl_registry_listener registry_listener = {
	.global		= global_add,
	.global_remove	= global_remove,
};

static void on_signal(int sig)
{
	stop = 1;
}

int main(int argc, char **argv)
{
	struct sigaction action = { .sa_handler = on_signal };
	struct pollfd fds[3];
	int64_t start;

	if (argc > 1)
		bitrate = atof(argv[1]) * 1000000;
	if (bitrate < 100000 || bitrate > 100000000 || isatty(STDOUT_FILENO)) {
		fprintf(stderr, "usage: a733-cast [Mbit/s] > video.h264\n");
		return 1;
	}
	sigaction(SIGINT, &action, NULL);
	sigaction(SIGTERM, &action, NULL);
	signal(SIGPIPE, SIG_IGN);

	display = wl_display_connect(NULL);
	if (!display)
		die("no desktop");
	wl_registry_add_listener(wl_display_get_registry(display),
				 &registry_listener, NULL);
	wl_display_roundtrip(display);
	if (!output || !screencopy || !dmabuf) {
		errno = ENOTSUP;
		die("the compositor lacks screen copy");
	}

	start = now_us();
	while (!stop) {
		capture_next();

		while (wl_display_prepare_read(display))
			wl_display_dispatch_pending(display);
		wl_display_flush(display);

		fds[0] = (struct pollfd){ .fd = wl_display_get_fd(display),
					  .events = POLLIN };
		/* Only the error matters here: nobody reads the video any more */
		fds[1] = (struct pollfd){ .fd = STDOUT_FILENO };
		/* With nothing to encode the encoder reports an error at once */
		fds[2] = (struct pollfd){ .fd = encoding() ? enc : -1,
					  .events = POLLIN };
		poll(fds, 3, 1000);
		if (fds[1].revents & (POLLERR | POLLHUP))
			break;

		if (fds[0].revents & POLLIN)
			wl_display_read_events(display);
		else
			wl_display_cancel_read(display);
		if (wl_display_dispatch_pending(display) < 0)
			die("the desktop went away");

		if (copied) {
			copied = false;
			zwlr_screencopy_frame_v1_destroy(frame);
			frame = NULL;
			encode(current);
		}
		if (enc >= 0)
			encoder_collect();
	}

	fprintf(stderr, "a733-cast: %lu frames, %.1f fps, %.2f Mbit/s\n", frames,
		frames * 1e6 / (now_us() - start),
		bytes * 8.0 / (now_us() - start));
	return 0;
}
