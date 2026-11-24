// SPDX-License-Identifier: MIT
layout(push_constant) uniform Frame { uvec2 extent; };
layout(std430, binding = 0) readonly buffer Input { uint rgbx[256]; uint words[]; };

int sample_height(ivec2 p)
{
	p = clamp(p, ivec2(0), ivec2(extent) - 1);
	uint i = uint(p.y) * extent.x + uint(p.x);
	return int((words[i >> 2] >> (8u * (i & 3u))) & 255u);
}

#ifdef TILED
shared int patch_height[100];
int tap(ivec2 p) { return patch_height[p.y * 10 + p.x]; }
#else
int tap(ivec2 p) { return sample_height(p); }
#endif

uvec3 surface_at(ivec2 p)
{
	int nw = tap(p + ivec2(-1, -1)), n = tap(p + ivec2(0, -1));
	int ne = tap(p + ivec2(1, -1)), w = tap(p + ivec2(-1, 0));
	int h = tap(p), e = tap(p + ivec2(1, 0));
	int sw = tap(p + ivec2(-1, 1)), s = tap(p + ivec2(0, 1));
	int se = tap(p + ivec2(1, 1));
	int slope = 3 * (se - nw) + (ne - sw) + 4 * (e - w) + 2 * (s - n);
	int light = clamp(192 + slope / 4, 96, 244);
	int low = min(min(n, s), min(w, e));
	uint band = h < 96 ? uint(h) >> 4 : uint(h) / 12u;
	uint low_band = h < 96 ? uint(low) >> 4 : uint(low) / 12u;
	uint line = band > low_band ? ((band & 3u) == 0u ? 2u : 1u) : 0u;
	if (h >= 96 && low < 96)
		line = 3u;
	return uvec3(h, light, line);
}

uvec3 color_at(uvec3 surface)
{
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
}
