// SPDX-License-Identifier: MIT
/*
 * Show the H.264 screen stream from a733-cast in a window.
 *
 * The video comes in on standard input. Keyboard and mouse go back through the
 * board's VNC server, which is only used for that: no VNC picture is requested.
 */
#include <arpa/inet.h>
#include <libavcodec/avcodec.h>
#include <netinet/tcp.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>
#include <SDL3/SDL.h>

static SDL_Mutex *lock;
static AVFrame *newest;
static Uint32 frame_event;
static int vnc = -1;
static int screen_w, screen_h;

static bool read_all(int fd, void *data, size_t n)
{
	for (char *p = data; n;) {
		ssize_t k = read(fd, p, n);

		if (k <= 0)
			return false;
		p += k;
		n -= k;
	}
	return true;
}

static void vnc_send(const void *data, size_t n)
{
	if (vnc >= 0 && send(vnc, data, n, MSG_NOSIGNAL) != (ssize_t)n) {
		fprintf(stderr, "a733-window: lost the keyboard and mouse link\n");
		close(vnc);
		vnc = -1;
	}
}

/* Log in to the VNC server at localhost. The SSH tunnel does the security. */
static bool vnc_open(int port)
{
	struct sockaddr_in addr = {
		.sin_family = AF_INET,
		.sin_port = htons(port),
		.sin_addr.s_addr = htonl(INADDR_LOOPBACK),
	};
	unsigned char buf[256];
	uint32_t result, len;
	int one = 1;

	vnc = socket(AF_INET, SOCK_STREAM | SOCK_CLOEXEC, 0);
	if (connect(vnc, (struct sockaddr *)&addr, sizeof(addr)))
		return false;
	setsockopt(vnc, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));

	/* Version, then the list of security types, of which 1 is "none" */
	if (!read_all(vnc, buf, 12))
		return false;
	vnc_send("RFB 003.008\n", 12);
	if (!read_all(vnc, buf, 1) || !buf[0] || !read_all(vnc, buf + 1, buf[0]) ||
	    !memchr(buf + 1, 1, buf[0]))
		return false;
	vnc_send("\1", 1);
	if (!read_all(vnc, &result, 4) || result)
		return false;

	/* Share the desktop, then skip the screen size, format and name */
	vnc_send("\1", 1);
	if (!read_all(vnc, buf, 24))
		return false;
	memcpy(&len, buf + 20, 4);
	for (len = ntohl(len); len; len--)
		if (!read_all(vnc, buf, 1))
			return false;
	return true;
}

static void send_pointer(int buttons, float x, float y)
{
	int px = SDL_clamp((int)x, 0, SDL_max(screen_w - 1, 0));
	int py = SDL_clamp((int)y, 0, SDL_max(screen_h - 1, 0));
	unsigned char m[6] = { 5, buttons, px >> 8, px, py >> 8, py };

	/* The size is not known before the first frame */
	if (screen_w)
		vnc_send(m, sizeof(m));
}

/* X11 key numbers, which VNC uses. Latin letters are the same in SDL. */
static uint32_t keysym(SDL_Keycode key)
{
	static const struct { SDL_Keycode key; uint32_t sym; } table[] = {
		{ SDLK_BACKSPACE, 0xff08 }, { SDLK_TAB, 0xff09 },
		{ SDLK_RETURN, 0xff0d }, { SDLK_ESCAPE, 0xff1b },
		{ SDLK_DELETE, 0xffff }, { SDLK_HOME, 0xff50 },
		{ SDLK_LEFT, 0xff51 }, { SDLK_UP, 0xff52 },
		{ SDLK_RIGHT, 0xff53 }, { SDLK_DOWN, 0xff54 },
		{ SDLK_PAGEUP, 0xff55 }, { SDLK_PAGEDOWN, 0xff56 },
		{ SDLK_END, 0xff57 }, { SDLK_INSERT, 0xff63 },
		{ SDLK_KP_ENTER, 0xff8d }, { SDLK_CAPSLOCK, 0xffe5 },
		{ SDLK_LSHIFT, 0xffe1 }, { SDLK_RSHIFT, 0xffe2 },
		{ SDLK_LCTRL, 0xffe3 }, { SDLK_RCTRL, 0xffe4 },
		{ SDLK_LALT, 0xffe9 }, { SDLK_RALT, 0xffea },
		{ SDLK_LGUI, 0xffeb }, { SDLK_RGUI, 0xffec },
	};

	for (size_t i = 0; i < SDL_arraysize(table); i++)
		if (table[i].key == key)
			return table[i].sym;
	if (key >= SDLK_F1 && key <= SDLK_F12)
		return 0xffbe + (key - SDLK_F1);
	if (key >= 0x20 && key <= 0xff)
		return key;
	return 0;
}

static void send_key(const SDL_KeyboardEvent *e)
{
	/* The key as typed, with Shift and AltGr already applied */
	uint32_t sym = keysym(SDL_GetKeyFromScancode(e->scancode, e->mod, false));
	unsigned char m[8] = { 4, e->down, 0, 0, sym >> 24, sym >> 16, sym >> 8, sym };

	if (sym)
		vnc_send(m, sizeof(m));
}

static int decode(void *unused)
{
	static uint8_t in[65536 + AV_INPUT_BUFFER_PADDING_SIZE];
	const AVCodec *codec = avcodec_find_decoder(AV_CODEC_ID_H264);
	AVCodecContext *ctx = avcodec_alloc_context3(codec);
	AVCodecParserContext *parser = av_parser_init(AV_CODEC_ID_H264);
	SDL_Event done = { .type = SDL_EVENT_QUIT };
	AVPacket *packet = av_packet_alloc();
	AVFrame *frame = av_frame_alloc();
	ssize_t n;

	/* Decoding several frames at once would be faster, but adds delay */
	ctx->flags |= AV_CODEC_FLAG_LOW_DELAY;
	ctx->thread_type = FF_THREAD_SLICE;
	if (avcodec_open2(ctx, codec, NULL))
		n = -1;
	else
		n = read(STDIN_FILENO, in, 65536);

	for (; n > 0; n = read(STDIN_FILENO, in, 65536)) {
		for (uint8_t *p = in; n > 0;) {
			int used = av_parser_parse2(parser, ctx, &packet->data,
						    &packet->size, p, n,
						    AV_NOPTS_VALUE,
						    AV_NOPTS_VALUE, 0);

			p += used;
			n -= used;
			if (!packet->size || avcodec_send_packet(ctx, packet))
				continue;
			while (!avcodec_receive_frame(ctx, frame)) {
				SDL_Event e = { .type = frame_event };

				SDL_LockMutex(lock);
				av_frame_unref(newest);
				av_frame_move_ref(newest, frame);
				SDL_UnlockMutex(lock);
				SDL_PushEvent(&e);
			}
		}
	}
	SDL_PushEvent(&done);
	return 0;
}

int main(int argc, char **argv)
{
	SDL_Window *window;
	SDL_Renderer *renderer;
	SDL_Texture *texture = NULL;
	int buttons = 0;
	float x = 0, y = 0;

	if (argc != 2) {
		fprintf(stderr, "usage: a733-window VNC-PORT < video.h264\n");
		return 1;
	}
	if (atoi(argv[1]) && !vnc_open(atoi(argv[1]))) {
		fprintf(stderr, "a733-window: no keyboard and mouse, only the picture\n");
		if (vnc >= 0)
			close(vnc);
		vnc = -1;
	}

	if (!SDL_Init(SDL_INIT_VIDEO) ||
	    !SDL_CreateWindowAndRenderer("Orange Pi", 1280, 720,
					 SDL_WINDOW_RESIZABLE, &window, &renderer)) {
		fprintf(stderr, "a733-window: %s\n", SDL_GetError());
		return 1;
	}
	frame_event = SDL_RegisterEvents(1);
	lock = SDL_CreateMutex();
	newest = av_frame_alloc();
	SDL_DetachThread(SDL_CreateThread(decode, "decode", NULL));

	for (SDL_Event e; SDL_WaitEvent(&e);) {
		if (e.type == SDL_EVENT_QUIT)
			break;
		SDL_ConvertEventToRenderCoordinates(renderer, &e);

		switch (e.type) {
		case SDL_EVENT_KEY_DOWN:
			if (e.key.key == SDLK_F11) {
				SDL_SetWindowFullscreen(window,
					!(SDL_GetWindowFlags(window) & SDL_WINDOW_FULLSCREEN));
				break;
			}
			send_key(&e.key);
			break;
		case SDL_EVENT_KEY_UP:
			if (e.key.key != SDLK_F11)
				send_key(&e.key);
			break;
		case SDL_EVENT_MOUSE_MOTION:
			x = e.motion.x;
			y = e.motion.y;
			send_pointer(buttons, x, y);
			break;
		case SDL_EVENT_MOUSE_BUTTON_DOWN:
		case SDL_EVENT_MOUSE_BUTTON_UP:
			if (e.button.button > 3)
				break;
			if (e.button.down)
				buttons |= 1 << (e.button.button - 1);
			else
				buttons &= ~(1 << (e.button.button - 1));
			send_pointer(buttons, e.button.x, e.button.y);
			break;
		case SDL_EVENT_MOUSE_WHEEL:
			/* VNC has no wheel, a notch is a click of button 4 or 5 */
			if (e.wheel.y) {
				send_pointer(buttons | (e.wheel.y > 0 ? 8 : 16), x, y);
				send_pointer(buttons, x, y);
			}
			break;
		}

		if (e.type != frame_event && e.type != SDL_EVENT_WINDOW_EXPOSED)
			continue;

		SDL_LockMutex(lock);
		if (newest->width && (newest->width != screen_w ||
				      newest->height != screen_h || !texture)) {
			SDL_PropertiesID props = SDL_CreateProperties();

			screen_w = newest->width;
			screen_h = newest->height;
			SDL_DestroyTexture(texture);
			SDL_SetNumberProperty(props, SDL_PROP_TEXTURE_CREATE_WIDTH_NUMBER, screen_w);
			SDL_SetNumberProperty(props, SDL_PROP_TEXTURE_CREATE_HEIGHT_NUMBER, screen_h);
			SDL_SetNumberProperty(props, SDL_PROP_TEXTURE_CREATE_FORMAT_NUMBER, SDL_PIXELFORMAT_IYUV);
			SDL_SetNumberProperty(props, SDL_PROP_TEXTURE_CREATE_ACCESS_NUMBER, SDL_TEXTUREACCESS_STREAMING);
			SDL_SetNumberProperty(props, SDL_PROP_TEXTURE_CREATE_COLORSPACE_NUMBER, SDL_COLORSPACE_BT601_LIMITED);
			texture = SDL_CreateTextureWithProperties(renderer, props);
			SDL_DestroyProperties(props);
			SDL_SetRenderLogicalPresentation(renderer, screen_w, screen_h,
							 SDL_LOGICAL_PRESENTATION_LETTERBOX);
		}
		if (texture)
			SDL_UpdateYUVTexture(texture, NULL,
					     newest->data[0], newest->linesize[0],
					     newest->data[1], newest->linesize[1],
					     newest->data[2], newest->linesize[2]);
		SDL_UnlockMutex(lock);

		SDL_RenderClear(renderer);
		if (texture)
			SDL_RenderTexture(renderer, texture, NULL, NULL);
		SDL_RenderPresent(renderer);
	}
	return 0;
}
