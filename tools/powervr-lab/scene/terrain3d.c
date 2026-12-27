// SPDX-License-Identifier: MIT
/*
 * terrain3d: indexed 3D relief viewer for the powervr-lab assets.
 *
 *   terrain3d link ASSETS
 *       Surfaceless ES3 link check on a 1x1 pbuffer. Requires the BXM .183
 *       shim fixture; compiles and links the sky and terrain programs only;
 *       never draws or reads pixels.
 *   terrain3d software ASSETS GRID NEW.ppm FRAMES ANGLE [START_SECONDS]
 *       Headless 960x600 surfaceless render on llvmpipe; one readback and
 *       a P6 dump after FRAMES frames.
 *   terrain3d window ASSETS GRID [FRAMES]   (SCENE_SDL build, x86_64 only)
 *       SDL GLES3 desktop viewer; optional bounded FRAMES presentation run.
 *
 * Never claims a hardware or pixel-success result; logs only what the GL
 * actually reports.
 */
#if defined(SCENE_SDL) && !defined(__x86_64__)
#error "window mode requires an x86_64 developer build"
#endif

#define _POSIX_C_SOURCE 200809L

#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES3/gl3.h>

#include <errno.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#ifdef SCENE_SDL
#include <SDL.h>
#endif

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

/* Vertices per side: 128 cells plus one, so grid 32/64/128 steps by 4/2/1. */
#define GRID_DIM 129
#define HEIGHT_SIZE (256 * 256)
#define SURFACE_SIZE (256 * 256 * 4)
#define MAX_SHADER 65536
#define WIN_W 960
#define WIN_H 600
#define SHIM_BVNC "36.56.104.183"

static const int grids[] = {32, 64, 128};

static int fail(const char *msg)
{
	fprintf(stderr, "%s\n", msg);
	return 1;
}

/* Bounded regular-file read into a NUL-terminated buffer. */
static char *read_text(const char *path)
{
	FILE *f = fopen(path, "rb");
	struct stat st;
	char *buf;
	long sz;

	if (!f) {
		fprintf(stderr, "cannot open %s\n", path);
		return NULL;
	}
	if (fstat(fileno(f), &st) || !S_ISREG(st.st_mode) ||
	    st.st_size < 1 || st.st_size > MAX_SHADER) {
		fclose(f);
		fprintf(stderr, "%s is not a regular bounded file\n", path);
		return NULL;
	}
	sz = st.st_size;
	buf = malloc(sz + 1);
	if (!buf) {
		fclose(f);
		return NULL;
	}
	if (fread(buf, 1, sz, f) != (size_t)sz || fgetc(f) != EOF ||
	    ferror(f)) {
		free(buf);
		fclose(f);
		fprintf(stderr, "short read on %s\n", path);
		return NULL;
	}
	buf[sz] = 0;
	fclose(f);
	return buf;
}

static int read_exact(const char *path, size_t want, uint8_t *dst)
{
	FILE *f = fopen(path, "rb");
	struct stat st;

	if (!f)
		return fail("cannot open asset file");
	if (fstat(fileno(f), &st) || !S_ISREG(st.st_mode) ||
	    (uintmax_t)st.st_size != (uintmax_t)want ||
	    fread(dst, 1, want, f) != want || fgetc(f) != EOF ||
	    ferror(f)) {
		fclose(f);
		fprintf(stderr, "%s is not an exact %zu-byte file\n", path, want);
		return 1;
	}
	fclose(f);
	return 0;
}

static int asset_path(char *out, size_t cap, const char *dir, const char *name)
{
	int n = snprintf(out, cap, "%s/%s", dir, name);

	return n < 0 || (size_t)n >= cap;
}

/* Compile + link a vertex/fragment pair; returns program or 0. */
static GLuint make_program(const char *dir, const char *vs_name,
			   const char *fs_name)
{
	char path[1024];
	char *vs_src, *fs_src;
	GLuint vs = 0, fs = 0, prog = 0;
	GLint ok = 0;
	char log[2048];

	if (asset_path(path, sizeof(path), dir, vs_name) ||
	    !(vs_src = read_text(path)))
		return 0;
	if (asset_path(path, sizeof(path), dir, fs_name) ||
	    !(fs_src = read_text(path))) {
		free(vs_src);
		return 0;
	}
	vs = glCreateShader(GL_VERTEX_SHADER);
	fs = glCreateShader(GL_FRAGMENT_SHADER);
	glShaderSource(vs, 1, (const GLchar *const *)&vs_src, NULL);
	glShaderSource(fs, 1, (const GLchar *const *)&fs_src, NULL);
	free(vs_src);
	free(fs_src);
	glCompileShader(vs);
	glGetShaderiv(vs, GL_COMPILE_STATUS, &ok);
	if (!ok) {
		glGetShaderInfoLog(vs, sizeof(log), NULL, log);
		fprintf(stderr, "%s: %s\n", vs_name, log);
		goto out;
	}
	glCompileShader(fs);
	glGetShaderiv(fs, GL_COMPILE_STATUS, &ok);
	if (!ok) {
		glGetShaderInfoLog(fs, sizeof(log), NULL, log);
		fprintf(stderr, "%s: %s\n", fs_name, log);
		goto out;
	}
	prog = glCreateProgram();
	glAttachShader(prog, vs);
	glAttachShader(prog, fs);
	glLinkProgram(prog);
	glGetProgramiv(prog, GL_LINK_STATUS, &ok);
	if (!ok) {
		glGetProgramInfoLog(prog, sizeof(log), NULL, log);
		fprintf(stderr, "link %s+%s: %s\n", vs_name, fs_name, log);
		glDeleteProgram(prog);
		prog = 0;
	}
out:
	glDeleteShader(vs);
	glDeleteShader(fs);
	return prog;
}

/* Vertex buffer: u16 uv grid, or packed [x, y, h, h] RGBA8 records. */
static int make_uv_vbo(GLuint *vbo, const char *dir, int packed)
{
	char path[1024];
	uint8_t *buf;
	/* Both the u16 UV grid and grid.xyhh take 4 bytes per vertex. */
	const size_t size = (size_t)GRID_DIM * GRID_DIM * 4;

	if (packed) {
		if (asset_path(path, sizeof(path), dir, "grid.xyhh"))
			return fail("asset path too long");
		buf = malloc(size);
		if (!buf)
			return fail("out of memory");
		if (read_exact(path, size, buf)) {
			free(buf);
			return 1;
		}
		for (unsigned i = 0; i < GRID_DIM * GRID_DIM; i++) {
			const uint8_t *v = buf + i * 4;

			if (v[0] != i % GRID_DIM || v[1] != i / GRID_DIM) {
				free(buf);
				return fail("grid.xyhh vertex order mismatch");
			}
			if (v[2] != v[3]) {
				free(buf);
				return fail("grid.xyhh height bytes differ; "
					    "expect duplicated R8 pair");
			}
		}
	} else {
		GLushort *uv = malloc(size);

		if (!uv)
			return fail("out of memory");
		/* UV is 0..65535 over 128 cells, rounded to nearest. */
		for (unsigned y = 0; y < GRID_DIM; y++)
			for (unsigned x = 0; x < GRID_DIM; x++) {
				uv[2 * (y * GRID_DIM + x) + 0] =
					(GLushort)((x * 65535u + 64u) / 128u);
				uv[2 * (y * GRID_DIM + x) + 1] =
					(GLushort)((y * 65535u + 64u) / 128u);
			}
		buf = (uint8_t *)uv;
	}
	glGenBuffers(1, vbo);
	glBindBuffer(GL_ARRAY_BUFFER, *vbo);
	glBufferData(GL_ARRAY_BUFFER, (GLsizeiptr)size, buf, GL_STATIC_DRAW);
	free(buf);
	return 0;
}

/* Complete index buffer for a grid: rows -> +z, CCW faces up. */
static int make_ibo(int grid, GLuint *ibo, GLsizei *count)
{
	int step = 128 / grid;
	GLushort *idx;
	size_t n = (size_t)6 * grid * grid, k = 0;

	idx = malloc(n * sizeof(*idx));
	if (!idx)
		return fail("out of memory");
	for (int y = 0; y < grid; y++)
		for (int x = 0; x < grid; x++) {
			GLushort a = (GLushort)((y * step) * GRID_DIM + x * step);
			GLushort b = a + step, c = a + GRID_DIM * step;
			GLushort d = c + step;

			idx[k++] = a;
			idx[k++] = c;
			idx[k++] = b;
			idx[k++] = b;
			idx[k++] = c;
			idx[k++] = d;
		}
	glGenBuffers(1, ibo);
	glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, *ibo);
	glBufferData(GL_ELEMENT_ARRAY_BUFFER, (GLsizeiptr)n * sizeof(*idx),
		     idx, GL_STATIC_DRAW);
	free(idx);
	*count = (GLsizei)n;
	return 0;
}

/* Choose exactly one asset of a raw/compressed pair; path + flag out. */
static int pick_asset(const char *dir, const char *raw, const char *etc2,
		      char *out, size_t cap, int *compressed)
{
	char p1[1024], p2[1024];
	struct stat s1, s2;
	int have1 = 0, have2 = 0;

	if (asset_path(p1, sizeof(p1), dir, raw) ||
	    asset_path(p2, sizeof(p2), dir, etc2))
		return fail("asset path too long");
	errno = 0;
	if (!lstat(p1, &s1)) {
		errno = 0;
		if (stat(p1, &s1) || !S_ISREG(s1.st_mode))
			return fail("raw asset is not a usable regular file");
		have1 = 1;
	} else if (errno != ENOENT)
		return fail("cannot lstat raw asset path");
	errno = 0;
	if (!lstat(p2, &s2)) {
		errno = 0;
		if (stat(p2, &s2) || !S_ISREG(s2.st_mode))
			return fail("compressed asset is not a usable "
				    "regular file");
		have2 = 1;
	} else if (errno != ENOENT)
		return fail("cannot lstat compressed asset path");
	if (have1 && have2)
		return fail("both raw and compressed assets present; refuse");
	if (!have1 && !have2)
		return fail("missing required asset file");
	*compressed = have2;
	return asset_path(out, cap, dir, have1 ? raw : etc2) ? fail("asset path too long") : 0;
}

/* Upload one full level-major ETC2 chain into the bound texture. */
static int put_etc2(GLenum target, const char *path, int side, int faces)
{
	size_t total = 0, offset = 0;
	uint8_t *bytes;

	for (int sz = side; sz >= 1; sz >>= 1) {
		size_t b = ((size_t)sz + 3) / 4;
		total += (size_t)faces * b * b * 8;
	}
	bytes = malloc(total);
	if (!bytes)
		return fail("out of memory");
	if (read_exact(path, total, bytes)) {
		free(bytes);
		return 1;
	}
	for (int level = 0, sz = side; sz >= 1; sz >>= 1, level++) {
		size_t b = ((size_t)sz + 3) / 4;
		/* ETC2 RGB8 takes 8 bytes per 4x4 block. */
		size_t block = b * b * 8;

		for (int i = 0; i < faces; i++) {
			GLenum t = target == GL_TEXTURE_CUBE_MAP
					   ? (GLenum)(GL_TEXTURE_CUBE_MAP_POSITIVE_X + i)
					   : target;

			glCompressedTexImage2D(t, level,
					       GL_COMPRESSED_RGB8_ETC2, sz,
					       sz, 0, (GLsizei)block,
					       bytes + offset);
			offset += block;
		}
	}
	free(bytes);
	return 0;
}

static GLuint upload_textures(const char *dir, GLuint tex[2])
{
	char path[1024], surf_path[1024];
	int surf_etc2;
	uint8_t *buf;

	if (pick_asset(dir, "surface.rgba", "surface.etc2", surf_path,
		       sizeof(surf_path), &surf_etc2))
		return 0;
	/* Height map first, then the raw surface if it is not ETC2. */
	buf = malloc(surf_etc2 ? HEIGHT_SIZE : SURFACE_SIZE);
	if (!buf) {
		fail("out of memory");
		return 0;
	}
	if (asset_path(path, sizeof(path), dir, "height.r8") ||
	    read_exact(path, HEIGHT_SIZE, buf)) {
		free(buf);
		return 0;
	}
	glGenTextures(2, tex);
	glActiveTexture(GL_TEXTURE0);
	glBindTexture(GL_TEXTURE_2D, tex[0]);
	glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER,
			surf_etc2 ? GL_LINEAR_MIPMAP_LINEAR : GL_LINEAR);
	glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
	glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
	glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
	glTexImage2D(GL_TEXTURE_2D, 0, GL_R8, 256, 256, 0, GL_RED,
		     GL_UNSIGNED_BYTE, buf);
	if (surf_etc2)
		glGenerateMipmap(GL_TEXTURE_2D);
	fprintf(stderr, "texture unit 0: R8 height (%s)\n",
		surf_etc2 ? "mipped" : "base");

	glActiveTexture(GL_TEXTURE1);
	glBindTexture(GL_TEXTURE_2D, tex[1]);
	glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER,
			GL_LINEAR_MIPMAP_LINEAR);
	glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
	glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
	glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
	fprintf(stderr, "texture unit 1: %s surface\n",
		surf_etc2 ? "ETC2" : "RGBA8");
	if (surf_etc2) {
		if (put_etc2(GL_TEXTURE_2D, surf_path, 256, 1)) {
			free(buf);
			glDeleteTextures(2, tex);
			return 0;
		}
	} else {
		if (read_exact(surf_path, SURFACE_SIZE, buf)) {
			free(buf);
			glDeleteTextures(2, tex);
			return 0;
		}
		glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 256, 256, 0, GL_RGBA,
			     GL_UNSIGNED_BYTE, buf);
		glGenerateMipmap(GL_TEXTURE_2D);
	}
	free(buf);
	return 1;
}

/* Prefiltered scenery cubemap: six 128x128 RGB8 faces, texture unit 2. */
static int upload_horizon(const char *dir)
{
	char hp[1024];
	int hz_etc2;
	uint8_t *raw;
	GLuint tex;

	if (pick_asset(dir, "horizon.rgb", "horizon.etc2", hp, sizeof(hp),
		       &hz_etc2))
		return 1;
	glActiveTexture(GL_TEXTURE2);
	glGenTextures(1, &tex);
	glBindTexture(GL_TEXTURE_CUBE_MAP, tex);
	glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_WRAP_S,
			GL_CLAMP_TO_EDGE);
	glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_WRAP_T,
			GL_CLAMP_TO_EDGE);
	glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_WRAP_R,
			GL_CLAMP_TO_EDGE);
	glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_MIN_FILTER,
			GL_LINEAR_MIPMAP_LINEAR);
	glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_MAG_FILTER,
			GL_LINEAR);
	fprintf(stderr, "texture unit 2: %s horizon\n",
		hz_etc2 ? "ETC2" : "RGB8");
	if (hz_etc2)
		return put_etc2(GL_TEXTURE_CUBE_MAP, hp, 128, 6);
	raw = malloc(6 * 128 * 128 * 3);
	if (!raw)
		return fail("out of memory");
	if (read_exact(hp, 6 * 128 * 128 * 3, raw)) {
		free(raw);
		return 1;
	}
	for (int i = 0; i < 6; i++)
		glTexImage2D(GL_TEXTURE_CUBE_MAP_POSITIVE_X + i, 0, GL_RGB8,
			     128, 128, 0, GL_RGB, GL_UNSIGNED_BYTE,
			     raw + i * 128 * 128 * 3);
	glGenerateMipmap(GL_TEXTURE_CUBE_MAP);
	free(raw);
	return 0;
}

/* Pre-baked compact index set: little-endian u16 triples, indices < 129^2. */
static int load_water_ibo(const char *dir, GLuint *ibo, GLsizei *count)
{
	char path[1024];
	FILE *f;
	struct stat st;
	uint8_t *raw;
	GLushort *idx;
	size_t n;

	if (asset_path(path, sizeof(path), dir, "water-lod.u16"))
		return fail("asset path too long");
	f = fopen(path, "rb");
	if (!f)
		return fail("cannot open water-lod.u16");
	if (fstat(fileno(f), &st) || !S_ISREG(st.st_mode) ||
	    st.st_size < 6 || st.st_size > 128 * 128 * 6 * 2 ||
	    st.st_size % 6) {
		fclose(f);
		return fail("water-lod.u16 has invalid size");
	}
	n = (size_t)st.st_size;
	raw = malloc(n);
	if (!raw) {
		fclose(f);
		return fail("out of memory");
	}
	if (fread(raw, 1, n, f) != n || fgetc(f) != EOF || ferror(f)) {
		free(raw);
		fclose(f);
		return fail("short water-lod.u16 read");
	}
	fclose(f);
	idx = malloc(n);
	if (!idx) {
		free(raw);
		return fail("out of memory");
	}
	for (size_t i = 0; i < n / 2; i++) {
		idx[i] = (GLushort)((unsigned)raw[2 * i] |
				    ((unsigned)raw[2 * i + 1] << 8));
		if (idx[i] >= 129 * 129) {
			free(raw);
			free(idx);
			return fail("water-lod.u16 index out of range");
		}
	}
	free(raw);
	glGenBuffers(1, ibo);
	glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, *ibo);
	glBufferData(GL_ELEMENT_ARRAY_BUFFER, (GLsizeiptr)n, idx,
		     GL_STATIC_DRAW);
	free(idx);
	*count = (GLsizei)(n / 2);
	return 0;
}

/* Grid CLI key -> scene IBO index, or -1. Exact strings only. */
static int grid_index(const char *s)
{
	if (!strcmp(s, "32"))
		return 0;
	if (!strcmp(s, "64"))
		return 1;
	if (!strcmp(s, "128"))
		return 2;
	if (!strcmp(s, "water"))
		return 3;
	return -1;
}

/* Complete GPU scene: programs, VBO, IBOs, cached uniform locations. */
struct scene {
	GLuint sky, terrain;
	GLuint vao, vbo;
	GLuint ibo[4];
	GLsizei icount[4];
	GLint view_loc, camera_loc;
	GLint sky_view_loc, sky_camera_loc;
};

static int scene_init(struct scene *sc, const char *dir)
{
	memset(sc, 0, sizeof(*sc));
	sc->view_loc = -1;
	sc->camera_loc = -1;
	sc->sky_view_loc = -1;
	sc->sky_camera_loc = -1;
	sc->sky = make_program(dir, "sky.vert", "sky.frag");
	sc->terrain = make_program(dir, "terrain.vert", "terrain.frag");
	if (!sc->sky || !sc->terrain)
		return fail("GL program build failed");
	glUseProgram(sc->terrain);
	glUniform1i(glGetUniformLocation(sc->terrain, "heightMap"), 0);
	glUniform1i(glGetUniformLocation(sc->terrain, "surfaceMap"), 1);
	glUniform1i(glGetUniformLocation(sc->terrain, "horizonMap"), 2);
	sc->view_loc = glGetUniformLocation(sc->terrain, "view");
	sc->camera_loc = glGetUniformLocation(sc->terrain, "camera");
	sc->sky_view_loc = glGetUniformLocation(sc->sky, "view");
	sc->sky_camera_loc = glGetUniformLocation(sc->sky, "camera");
	glUseProgram(sc->sky);
	glUniform1i(glGetUniformLocation(sc->sky, "horizonMap"), 2);
	/* The packed-grid shader binds gridHeight at attribute location 0. */
	int packed = glGetAttribLocation(sc->terrain, "gridHeight") == 0;

	if (glGetAttribLocation(sc->terrain, "bakedHeight") >= 0)
		return fail("legacy static shader: use its matching viewer "
			    "or rebake assets");
	fprintf(stderr, "vertex input: %s\n",
		packed ? "packed grid + baked height"
		       : "u16 UV + sampled height");
	glGenVertexArrays(1, &sc->vao);
	glBindVertexArray(sc->vao);
	if (make_uv_vbo(&sc->vbo, dir, packed))
		return 1;
	glEnableVertexAttribArray(0);
	glVertexAttribPointer(0, packed ? 4 : 2,
			      packed ? GL_UNSIGNED_BYTE : GL_UNSIGNED_SHORT,
			      GL_TRUE, 4, NULL);
	for (int i = 0; i < 3; i++)
		if (make_ibo(grids[i], &sc->ibo[i], &sc->icount[i]))
			return 1;
	if (load_water_ibo(dir, &sc->ibo[3], &sc->icount[3]))
		return 1;
	return upload_horizon(dir);
}

/* Uniform state into cached locations; cy/sy computed by the caller. */
static void set_camera(GLint view_loc, GLint camera_loc, float cy, float sy,
		     double aspect, double seconds)
{
	glUniform4f(view_loc, cy, sy, (float)aspect, (float)seconds);
	glUniform3f(camera_loc, 4.85f * cy, 1.72f, 4.85f * sy);
}

/* One frame: terrain indices first (early depth), sky fills the rest. */
static void draw_frame(const struct scene *sc, int gi, double yr,
		       double aspect, double seconds)
{
	static const GLenum depth = GL_DEPTH;
	float cy = (float)cos(yr), sy = (float)sin(yr);

	glDisable(GL_BLEND);
	glDisable(GL_DITHER);
	glDepthMask(GL_TRUE);
	glClear(GL_DEPTH_BUFFER_BIT);
	glEnable(GL_DEPTH_TEST);
	glDepthFunc(GL_LESS);
	glEnable(GL_CULL_FACE);
	glCullFace(GL_BACK);
	glUseProgram(sc->terrain);
	set_camera(sc->view_loc, sc->camera_loc, cy, sy, aspect, seconds);
	glDrawElements(GL_TRIANGLES, sc->icount[gi], GL_UNSIGNED_SHORT, NULL);

	glDepthMask(GL_FALSE);
	glDepthFunc(GL_LEQUAL);
	glDisable(GL_CULL_FACE);
	glUseProgram(sc->sky);
	set_camera(sc->sky_view_loc, sc->sky_camera_loc, cy, sy, aspect,
		   seconds);
	glDrawArrays(GL_TRIANGLES, 0, 3);

	/* Depth is dead after the frame; let TBDR discard it (never color). */
	glInvalidateFramebuffer(GL_FRAMEBUFFER, 1, &depth);
}

/* Surfaceless EGL ES3 context on a W x H pbuffer; ES3 only, no fallback. */
static int egl_setup(int w, int h, EGLDisplay *dpy, EGLContext *ctx,
		     EGLSurface *surf)
{
	EGLDisplay d;
	EGLint maj, min, ncfg;
	EGLConfig cfg, cfgs[32];
	EGLint cfgattr[] = {
		EGL_SURFACE_TYPE, EGL_PBUFFER_BIT,
		EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT,
		EGL_RED_SIZE, 8,
		EGL_GREEN_SIZE, 8,
		EGL_BLUE_SIZE, 8,
		EGL_ALPHA_SIZE, 8,
		EGL_DEPTH_SIZE, 24,
		EGL_NONE,
	};
	EGLint ctxattr[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE};
	EGLint pbattr[] = {EGL_WIDTH, w, EGL_HEIGHT, h, EGL_NONE};
	GLint glmaj = 0;

	d = eglGetPlatformDisplay(EGL_PLATFORM_SURFACELESS_MESA,
				EGL_DEFAULT_DISPLAY, NULL);
	if (d == EGL_NO_DISPLAY)
		return fail("eglGetPlatformDisplay failed");
	if (!eglInitialize(d, &maj, &min))
		return fail("eglInitialize failed");
	if (!eglBindAPI(EGL_OPENGL_ES_API))
		return fail("eglBindAPI failed");
	if (!eglChooseConfig(d, cfgattr, cfgs, 32, &ncfg) || !ncfg)
		return fail("no surfaceless ES3 pbuffer config");
	for (cfg = NULL; ncfg-- > 0;) {
		EGLConfig c = cfgs[ncfg];
		EGLint r, g, b, a, depth, samples;

		eglGetConfigAttrib(d, c, EGL_RED_SIZE, &r);
		eglGetConfigAttrib(d, c, EGL_GREEN_SIZE, &g);
		eglGetConfigAttrib(d, c, EGL_BLUE_SIZE, &b);
		eglGetConfigAttrib(d, c, EGL_ALPHA_SIZE, &a);
		eglGetConfigAttrib(d, c, EGL_DEPTH_SIZE, &depth);
		eglGetConfigAttrib(d, c, EGL_SAMPLES, &samples);
		if (r == 8 && g == 8 && b == 8 && a == 8 && depth >= 24 &&
		    samples == 0) {
			cfg = c;
			break;
		}
	}
	if (!cfg)
		return fail("no config with RGB8 depth24 and zero MSAA");
	*ctx = eglCreateContext(d, cfg, EGL_NO_CONTEXT, ctxattr);
	if (*ctx == EGL_NO_CONTEXT)
		return fail("no ES3 context");
	*surf = eglCreatePbufferSurface(d, cfg, pbattr);
	if (*surf == EGL_NO_SURFACE)
		return fail("eglCreatePbufferSurface failed");
	if (!eglMakeCurrent(d, *surf, *surf, *ctx))
		return fail("eglMakeCurrent failed");
	glGetIntegerv(GL_MAJOR_VERSION, &glmaj);
	if (glmaj < 3)
		return fail("GL context is not ES3");
	(void)maj;
	(void)min;
	*dpy = d;
	return 0;
}

static void egl_teardown(EGLDisplay d, EGLContext c, EGLSurface s)
{
	eglMakeCurrent(d, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
	eglDestroySurface(d, s);
	eglDestroyContext(d, c);
	eglTerminate(d);
}

static int write_p6(const char *path, const uint8_t *px, int w, int h)
{
	FILE *f = fopen(path, "wbx");
	uint8_t row[3 * WIN_W];
	int err = 0;

	if (!f)
		return fail("cannot create output (exists or unwritable)");
	if (fprintf(f, "P6\n%d %d\n255\n", w, h) < 0)
		err = 1;
	/* GL readback is bottom-up; emit top-down rows, one fwrite each. */
	for (int y = h - 1; y >= 0 && !err; y--) {
		const uint8_t *src = px + (size_t)y * w * 4;

		for (int x = 0; x < w; x++)
			memcpy(row + 3 * x, src + 4 * x, 3);
		if (fwrite(row, 3, w, f) != (size_t)w)
			err = 1;
	}
	if (fclose(f) || err) {
		unlink(path);
		return fail("output write failed; partial file removed");
	}
	return 0;
}

static int run_link(const char *dir)
{
	const char *bvnc = getenv("PVR_SHIM_DEVICE_BVNC");
	EGLDisplay d;
	EGLContext c;
	EGLSurface s;
	const char *r;
	struct scene sc;

	if (!bvnc || strcmp(bvnc, SHIM_BVNC))
		return fail("link mode requires PVR_SHIM_DEVICE_BVNC=" SHIM_BVNC);
	if (egl_setup(1, 1, &d, &c, &s))
		return 1;
	r = (const char *)glGetString(GL_RENDERER);
	if (!r || !strstr(r, "zink") || !strstr(r, "BXM-4-64 MC1") ||
	    !strstr(r, "IMAGINATION_OPEN_SOURCE_MESA")) {
		egl_teardown(d, c, s);
		return fail("renderer is not the BXM zink fixture");
	}
	sc.sky = make_program(dir, "sky.vert", "sky.frag");
	sc.terrain = make_program(dir, "terrain.vert", "terrain.frag");
	if (!sc.sky || !sc.terrain) {
		egl_teardown(d, c, s);
		return fail("GL program build failed");
	}
	printf("GL programs linked: %s\n", r);
	egl_teardown(d, c, s);
	return 0;
}

static int run_software(const char *dir, int gi, const char *out,
			int frames, double angle, double start)
{
	EGLDisplay d;
	EGLContext c;
	EGLSurface s;
	const char *ver, *rend;
	struct scene sc;
	uint8_t *px;
	double aspect = (double)WIN_W / WIN_H;
	int rc = 1;

	if (egl_setup(WIN_W, WIN_H, &d, &c, &s))
		return 1;
	ver = (const char *)glGetString(GL_VERSION);
	rend = (const char *)glGetString(GL_RENDERER);
	if (!rend || !strstr(rend, "llvmpipe")) {
		egl_teardown(d, c, s);
		return fail("renderer is not llvmpipe; refusing software mode");
	}

	if (scene_init(&sc, dir) || !upload_textures(dir, (GLuint[]){0, 0}) ||
	    glGetError() != GL_NO_ERROR) {
		egl_teardown(d, c, s);
		return fail("scene setup failed");
	}
	glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, sc.ibo[gi]);
	glViewport(0, 0, WIN_W, WIN_H);

	if (gi == 3)
		fprintf(stderr,
			"GL %s | %s | grid water | %d triangles | %d frames\n",
			ver ? ver : "?", rend, sc.icount[gi] / 3, frames);
	else
		fprintf(stderr,
			"GL %s | %s | grid %d | %d triangles | %d frames\n",
			ver ? ver : "?", rend, grids[gi], sc.icount[gi] / 3,
			frames);
	/* ANGLE is in degrees; each frame adds 0.75 degrees and 1/24 s. */
	for (int f = 0; f < frames; f++)
		draw_frame(&sc, gi, (angle + f * 0.75) * M_PI / 180.0,
			   aspect, start + f / 24.0);

	px = malloc((size_t)WIN_W * WIN_H * 4);
	if (!px) {
		egl_teardown(d, c, s);
		return fail("out of memory");
	}
	glReadPixels(0, 0, WIN_W, WIN_H, GL_RGBA, GL_UNSIGNED_BYTE, px);
	if (glGetError() != GL_NO_ERROR) {
		free(px);
		egl_teardown(d, c, s);
		return fail("glReadPixels failed");
	}
	rc = write_p6(out, px, WIN_W, WIN_H);
	free(px);
	if (!rc)
		printf("relief output written: %s\n", out);
	egl_teardown(d, c, s);
	return rc;
}

#ifdef SCENE_SDL
static int run_window(const char *dir, int gi, int max_frames)
{
	SDL_Window *win;
	SDL_GLContext glc;
	struct scene sc;
	GLuint tex[2];
	int anim = 1, run = 1, frames = 0;
	double yaw = -44.0 * M_PI / 180.0;
	double wave = 0.0;
	uint64_t freq, last;

	if (SDL_Init(SDL_INIT_VIDEO))
		return fail("SDL_Init failed");
	SDL_GL_SetAttribute(SDL_GL_CONTEXT_PROFILE_MASK,
			    SDL_GL_CONTEXT_PROFILE_ES);
	SDL_GL_SetAttribute(SDL_GL_CONTEXT_MAJOR_VERSION, 3);
	SDL_GL_SetAttribute(SDL_GL_CONTEXT_MINOR_VERSION, 0);
	SDL_GL_SetAttribute(SDL_GL_DOUBLEBUFFER, 1);
	SDL_GL_SetAttribute(SDL_GL_DEPTH_SIZE, 24);
	win = SDL_CreateWindow("terrain3d", SDL_WINDOWPOS_CENTERED,
			       SDL_WINDOWPOS_CENTERED, WIN_W, WIN_H,
			       SDL_WINDOW_OPENGL | SDL_WINDOW_RESIZABLE);
	if (!win || !(glc = SDL_GL_CreateContext(win)))
		return fail("SDL GL window/context failed");
	SDL_GL_SetSwapInterval(1);
	fprintf(stderr, "GL %s | %s\n",
		(const char *)glGetString(GL_VERSION),
		(const char *)glGetString(GL_RENDERER));
	if (scene_init(&sc, dir) || !upload_textures(dir, tex) ||
	    glGetError() != GL_NO_ERROR)
		return fail("scene setup failed");

	freq = SDL_GetPerformanceFrequency();
	last = SDL_GetPerformanceCounter();
	while (run) {
		SDL_Event ev;
		int dw, dh;
		uint64_t now = SDL_GetPerformanceCounter();
		double dt = (double)(now - last) / (double)freq;

		if (dt > 0.25)
			dt = 0.25; /* cap after minimize/suspend */
		last = now;
		while (SDL_PollEvent(&ev)) {
			if (ev.type == SDL_QUIT)
				run = 0;
			if (ev.type == SDL_KEYDOWN) {
				switch (ev.key.keysym.sym) {
				case SDLK_ESCAPE: run = 0; break;
				case SDLK_LEFT: yaw -= 0.1; break;
				case SDLK_RIGHT: yaw += 0.1; break;
				case SDLK_SPACE: anim = !anim; break;
				case SDLK_1: gi = 0; break;
				case SDLK_2: gi = 1; break;
				case SDLK_3: gi = 2; break;
				case SDLK_4: gi = 3; break;
				}
			}
		}
		SDL_GL_GetDrawableSize(win, &dw, &dh);
		if (!dw || !dh) {
			SDL_Delay(50);
			continue;
		}
		if (anim) {
			yaw += dt * 15.0 * M_PI / 180.0;
			wave += dt;
			if (wave > 86400.0)
				wave = fmod(wave, 86400.0);
		}
		glViewport(0, 0, dw, dh);
		glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, sc.ibo[gi]);
		draw_frame(&sc, gi, yaw, (double)dw / dh, wave);
		if (glGetError() != GL_NO_ERROR)
			return fail("GL error in window frame");
		SDL_GL_SwapWindow(win);
		if (max_frames > 0 && ++frames >= max_frames)
			break;
	}
	SDL_GL_DeleteContext(glc);
	SDL_DestroyWindow(win);
	SDL_Quit();
	return 0;
}
#endif

int main(int argc, char **argv)
{
	if (argc == 3 && !strcmp(argv[1], "link"))
		return run_link(argv[2]);
	if ((argc == 7 || argc == 8) && !strcmp(argv[1], "software")) {
		char *e;
		int gi = grid_index(argv[3]);
		long frames;
		double angle, start = 0.0;

		if (gi < 0)
			return fail("grid must be 32, 64, 128 or water");
		frames = strtol(argv[5], &e, 10);
		if (*e || frames < 1 || frames > 180)
			return fail("FRAMES must be 1..180");
		errno = 0;
		angle = strtod(argv[6], &e);
		if (errno || !*argv[6] || *e || !isfinite(angle) ||
		    fabs(angle) > 3600)
			return fail("ANGLE must be finite, |ANGLE| <= 3600");
		if (argc == 8) {
			errno = 0;
			start = strtod(argv[7], &e);
			if (errno || !*argv[7] || *e || !isfinite(start) ||
			    start < 0.0 || start > 600.0)
				return fail("START_SECONDS must be finite, "
					    "0..600");
		}
		return run_software(argv[2], gi, argv[4], (int)frames, angle,
				    start);
	}
#ifdef SCENE_SDL
	if ((argc == 4 || argc == 5) && !strcmp(argv[1], "window")) {
		char *e;
		int gi = grid_index(argv[3]);
		long frames = 0;

		if (gi < 0)
			return fail("grid must be 32, 64, 128 or water");
		if (argc == 5) {
			frames = strtol(argv[4], &e, 10);
			if (*e || frames < 1 || frames > 180)
				return fail("FRAMES must be 1..180");
		}
		return run_window(argv[2], gi, (int)frames);
	}
#endif
	return fail("usage: terrain3d link ASSETS\n"
		    "       terrain3d software ASSETS GRID NEW.ppm FRAMES ANGLE [START_SECONDS]\n"
		    "       terrain3d window ASSETS GRID [FRAMES]");
}
