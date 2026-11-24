// SPDX-License-Identifier: MIT
layout(push_constant) uniform Frame { uvec2 extent; };
layout(std430, binding = 0) readonly buffer Input {
#ifdef TONE_TABLE
	uint tones[149 * 672];
#else
	uint rgbx[256];
#endif
	uint words[];
};

int height_at(uint i)
{
	return int((words[i >> 2] >> (8u * (i & 3u))) & 255u);
}

#ifdef TILED
int sample_height(ivec2 p)
{
	p = clamp(p, ivec2(0), ivec2(extent) - 1);
	uint i = uint(p.y) * extent.x + uint(p.x);
	return height_at(i);
}

shared int patch_height[100];
int tap(ivec2 p) { return patch_height[p.y * 10 + p.x]; }
#endif

uvec3 surface_at(ivec2 p)
{
#ifdef TILED
	int nw = tap(p + ivec2(-1, -1)), n = tap(p + ivec2(0, -1));
	int ne = tap(p + ivec2(1, -1)), w = tap(p + ivec2(-1, 0));
	int h = tap(p), e = tap(p + ivec2(1, 0));
	int sw = tap(p + ivec2(-1, 1)), s = tap(p + ivec2(0, 1));
	int se = tap(p + ivec2(1, 1));
#else
	// Valid pixels only: clamp the row and column bases once for all taps.
	uint x = uint(p.x), y = uint(p.y), row = y * extent.x;
	uint top = row - (y == 0u ? 0u : extent.x);
	uint bot = row + (y + 1u == extent.y ? 0u : extent.x);
	uint l = uint(max(0, p.x - 1)), r = min(x + 1u, extent.x - 1u);
	int nw = height_at(top + l), n = height_at(top + x), ne = height_at(top + r);
	int w = height_at(row + l), h = height_at(row + x), e = height_at(row + r);
	int sw = height_at(bot + l), s = height_at(bot + x), se = height_at(bot + r);
#endif
	int slope = 3 * (se - nw) + (ne - sw) + 4 * (e - w) + 2 * (s - n);
	int light = clamp(192 + slope / 4, 96, 244);
	int low = min(min(n, s), min(w, e));
#ifdef TONE_TABLE
	// A contour always uses the ink strength of the current elevation band.
	uint threshold = h < 96 ? uint(h) & ~15u : uint(h) / 12u * 12u;
	uint slot = uint(h) + (uint(low) < threshold ? 256u : 0u);
	if (h >= 96 && low < 96)
		slot = uint(h) + 416u;
	return uvec3(slot, light, 0);
#else
	uint band = h < 96 ? uint(h) >> 4 : uint(h) / 12u;
	uint low_band = h < 96 ? uint(low) >> 4 : uint(low) / 12u;
	uint line = band > low_band ? ((band & 3u) == 0u ? 2u : 1u) : 0u;
	if (h >= 96 && low < 96)
		line = 3u;
	return uvec3(h, light, line);
#endif
}

uvec3 color_at(uvec3 surface)
{
#ifdef TONE_TABLE
	uint packed = tones[(surface.y - 96u) * 672u + surface.x];
	return uvec3(packed, packed >> 8, packed >> 16) & 255u;
#else
	uint packed = rgbx[surface.x];
	uvec3 base = uvec3(packed, packed >> 8, packed >> 16) & 255u;
	uvec3 c = min(uvec3(255), base * surface.y / 192u);
	if (surface.z == 3u)
		c = (c + 2u * uvec3(253, 232, 175)) / 3u;
	else if (surface.z != 0u) {
		uint ink = surface.z == 2u ? 4u : 2u;
		c = (c * (12u - ink) + uvec3(23, 53, 63) * ink) / 12u;
	}
	return c;
#endif
}
