// SPDX-License-Identifier: MIT
/*
 * relief-cpu: dependency-free CPU relief filter, scalar math identical to
 * the shader/oracle path. AArch64 gains a NEON Sobel fast path; no Vulkan,
 * no DRM, no threads, no timing.
 *
 *   relief-cpu PALETTE.rgba WIDTH HEIGHT < heights.u8 > out.ppm
 *
 * stdin: exactly WIDTH*HEIGHT raw u8 heights, top-to-bottom.
 * stdout: "P6\n<w> <h>\n255\n" then RGB bytes only. Errors on stderr.
 */
#define _POSIX_C_SOURCE 200809L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

#if defined(__aarch64__)
#include <arm_neon.h>

static inline int16x8_t diff8(uint8x8_t a, uint8x8_t b)
{
	return vreinterpretq_s16_u16(vsubl_u8(a, b));
}
#endif

#define MAX_DIM 4096
#define PALETTE_SIZE 1024

static int fail(const char *msg)
{
	fprintf(stderr, "%s\n", msg);
	return 1;
}

static int parse_dim(const char *s, uint32_t *out)
{
	char *end = NULL;
	unsigned long v;

	v = strtoul(s, &end, 10);
	if (!end || *end || v < 1 || v > MAX_DIM)
		return 1;
	*out = (uint32_t)v;
	return 0;
}

/* Read exactly `want` bytes of a stream; confirm EOF after them. */
static int read_exact(FILE *f, size_t want, uint8_t *out)
{
	if (fread(out, 1, want, f) != want || ferror(f))
		return fail("short read on input");
	if (fgetc(f) != EOF || ferror(f))
		return fail("input is larger than expected");
	return 0;
}

static void color_pixel(unsigned z, int light, unsigned low,
			const uint8_t *pal, uint8_t *dst)
{
	static const uint8_t coast[3] = {253, 232, 175};
	static const uint8_t ink[3] = {23, 53, 63};
	unsigned band = z < 96 ? z / 16 : z / 12;
	unsigned lowband = z < 96 ? low / 16 : low / 12;
	unsigned strength = band % 4 == 0 ? 4 : 2;
	uint8_t c[3];

	for (int ch = 0; ch < 3; ch++) {
		unsigned v = (unsigned)pal[4 * z + ch] * (unsigned)light / 192;

		c[ch] = v > 255 ? 255 : (uint8_t)v;
	}
	if (low < 96 && z >= 96)
		for (int ch = 0; ch < 3; ch++)
			c[ch] = (uint8_t)((c[ch] + 2 * coast[ch]) / 3);
	else if (lowband < band)
		for (int ch = 0; ch < 3; ch++)
			c[ch] = (uint8_t)((c[ch] * (12 - strength) +
					   ink[ch] * strength) / 12);
	dst[0] = c[0];
	dst[1] = c[1];
	dst[2] = c[2];
}

static unsigned clamp_x(int x, uint32_t w)
{
	return x < 0 ? 0 : (unsigned)x >= w ? w - 1 : (unsigned)x;
}

static int light_at(const uint8_t *up, const uint8_t *cur,
		    const uint8_t *dn, int x, uint32_t w)
{
	int nw = up[clamp_x(x - 1, w)], n = up[x], ne = up[clamp_x(x + 1, w)];
	int wv = cur[clamp_x(x - 1, w)], e = cur[clamp_x(x + 1, w)];
	int sw = dn[clamp_x(x - 1, w)], s = dn[x], se = dn[clamp_x(x + 1, w)];
	int dot = 3 * (se - nw) + (ne - sw) + 4 * (e - wv) + 2 * (s - n);
	/* 192 is flat ground. Slope moves it, clamped to 96..244. */
	int light = 192 + dot / 4;

	return light < 96 ? 96 : light > 244 ? 244 : light;
}

static unsigned low_at(const uint8_t *up, const uint8_t *cur,
		       const uint8_t *dn, int x, uint32_t w)
{
	unsigned n = up[x], s = dn[x];
	unsigned wv = cur[clamp_x(x - 1, w)], e = cur[clamp_x(x + 1, w)];
	unsigned a = n < s ? n : s, b = wv < e ? wv : e;

	return a < b ? a : b;
}

/* One output RGB scanline from three input height scanlines. */
static void shade_row(const uint8_t *up, const uint8_t *cur,
		      const uint8_t *dn, uint32_t w, const uint8_t *pal,
		      uint8_t *rgb)
{
	int x = 0;

	color_pixel(cur[0], light_at(up, cur, dn, 0, w),
		    low_at(up, cur, dn, 0, w), pal, rgb);
	x = 1;
#if defined(__aarch64__)
	while (x + 8 < (int)w) {
		uint8x8_t nw = vld1_u8(up + x - 1), n = vld1_u8(up + x);
		uint8x8_t ne = vld1_u8(up + x + 1);
		uint8x8_t wv = vld1_u8(cur + x - 1), e = vld1_u8(cur + x + 1);
		uint8x8_t sw = vld1_u8(dn + x - 1), s = vld1_u8(dn + x);
		uint8x8_t se = vld1_u8(dn + x + 1);
		uint8x8_t zv = vld1_u8(cur + x);
		int16x8_t dot = vaddq_s16(
			vaddq_s16(vmulq_n_s16(diff8(se, nw), 3),
				  diff8(ne, sw)),
			vaddq_s16(vmulq_n_s16(diff8(e, wv), 4),
				  vmulq_n_s16(diff8(s, n), 2)));
		/* C's dot / 4 rounds toward zero; add 3 when dot < 0. */
		int16x8_t bias = vandq_s16(vshrq_n_s16(dot, 15),
					   vdupq_n_s16(3));
		int16x8_t light = vminq_s16(
			vdupq_n_s16(244),
			vmaxq_s16(vdupq_n_s16(96),
				  vaddq_s16(vdupq_n_s16(192),
					    vshrq_n_s16(
						    vaddq_s16(dot, bias), 2))));
		uint8x8_t low = vmin_u8(vmin_u8(n, s), vmin_u8(wv, e));
		int16_t lv[8];
		uint8_t zl[8], ll[8];

		vst1q_s16(lv, light);
		vst1_u8(zl, zv);
		vst1_u8(ll, low);
		for (int i = 0; i < 8; i++)
			color_pixel(zl[i], lv[i], ll[i], pal,
				    rgb + 3 * (x + i));
		x += 8;
	}
#endif
	for (; x < (int)w; x++)
		color_pixel(cur[x], light_at(up, cur, dn, x, w),
			    low_at(up, cur, dn, x, w), pal, rgb + 3 * x);
}

int main(int argc, char **argv)
{
	uint32_t w, h;
	uint8_t pal[PALETTE_SIZE];
	uint8_t rows[3][MAX_DIM];
	uint8_t rgb[3 * MAX_DIM];
	uint8_t check[4 * MAX_DIM];
	const char *match = NULL;
	FILE *f, *mf = NULL;

	if (argc == 6) {
		if (strcmp(argv[4], "--match-rgba"))
			return fail("usage: relief-cpu PALETTE.rgba WIDTH HEIGHT [--match-rgba FILE]");
		match = argv[5];
	} else if (argc != 4)
		return fail("usage: relief-cpu PALETTE.rgba WIDTH HEIGHT [--match-rgba FILE]");
	if (parse_dim(argv[2], &w) || parse_dim(argv[3], &h))
		return fail("usage: relief-cpu PALETTE.rgba WIDTH HEIGHT [--match-rgba FILE]");
	f = fopen(argv[1], "rb");
	if (!f)
		return fail("cannot open palette");
	if (read_exact(f, PALETTE_SIZE, pal))
		return 1;
	if (fclose(f))
		return fail("palette close failed");

	if (match) {
		struct stat st;

		mf = fopen(match, "rb");
		if (!mf)
			return fail("cannot open match file");
		if (fstat(fileno(mf), &st) || !S_ISREG(st.st_mode) ||
		    (uintmax_t)st.st_size != (uintmax_t)((size_t)w * h * 4))
			return fail("readback length differs");
	}

	/* Prime rotating rows; y-1 clamps to row 0 when y == 0. */
	if (fread(rows[0], 1, w, stdin) != w)
		return fail("short heights input");

	if (printf("P6\n%u %u\n255\n", w, h) < 0)
		return fail("stdout write failed");

	for (uint32_t y = 0; y < h; y++) {
		const uint8_t *cur = rows[y % 3];
		const uint8_t *up = y ? rows[(y - 1) % 3] : cur;
		const uint8_t *dn;

		if (y + 1 < h) {
			if (fread(rows[(y + 1) % 3], 1, w, stdin) != w)
				return fail("short heights input");
			dn = rows[(y + 1) % 3];
		} else {
			dn = cur;
		}
		shade_row(up, cur, dn, w, pal, rgb);
		if (mf) {
			/* The match file is top-down RGBA rows. */
			if (fread(check, 4, w, mf) != w)
				return fail("readback length differs");
			for (uint32_t x = 0; x < w; x++) {
				const uint8_t *p = check + 4 * x;

				if (p[0] == rgb[3 * x] && p[1] == rgb[3 * x + 1] &&
				    p[2] == rgb[3 * x + 2] && p[3] == 255)
					continue;
				for (int ch = 0; ch < 4; ch++) {
					unsigned want = ch == 3 ? 255
							: rgb[3 * x + ch];

					if (p[ch] != want) {
						fprintf(stderr,
							"pixel (%u,%u) channel %c: got %u, expected %u\n",
							x, y, "RGBA"[ch],
							(unsigned)p[ch], want);
						return 1;
					}
				}
			}
		}
		if (fwrite(rgb, 3, w, stdout) != w)
			return fail("stdout write failed");
	}
	if (fgetc(stdin) != EOF || ferror(stdin))
		return fail("unexpected trailing data or heights input error");
	if (mf) {
		if (fgetc(mf) != EOF || ferror(mf))
			return fail("readback length differs");
		fclose(mf);
	}
	if (fflush(stdout) || ferror(stdout))
		return fail("stdout write failed");
	return 0;
}
