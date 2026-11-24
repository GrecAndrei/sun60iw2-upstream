#version 450
// SPDX-License-Identifier: MIT
layout(push_constant) uniform Frame { uvec2 extent; };
layout(std430, binding = 0) readonly buffer Palette { uint rgbx[256]; };
layout(std430, binding = 1) readonly buffer Field { uint field[]; };
layout(location = 0) out uvec4 rgba;

void main()
{
	uvec2 p = uvec2(gl_FragCoord.xy);
	uint f = field[p.y * extent.x + p.x];
	uint h = f & 255u, light = (f >> 8) & 255u, line = f >> 16;
	uint packed = rgbx[h];
	uvec3 base = uvec3(packed, packed >> 8, packed >> 16) & 255u;
	uvec3 c = min(uvec3(255), base * light / 192u);
	if (line == 3u)
		c = (c + 2u * uvec3(253, 232, 175)) / 3u;
	else if (line != 0u) {
		uint ink = line == 2u ? 4u : 2u;
		c = (c * (12u - ink) + uvec3(23, 53, 63) * ink) / 12u;
	}
	rgba = uvec4(c, 255);
}
