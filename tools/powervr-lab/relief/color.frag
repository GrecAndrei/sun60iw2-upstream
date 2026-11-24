#version 450
// SPDX-License-Identifier: MIT
#extension GL_GOOGLE_include_directive : require
#include "surface.glsl"
#ifndef RASTER
layout(std430, binding = 1) readonly buffer Field { uint field[]; };
#endif
layout(location = 0) out uvec4 rgba;

void main()
{
	uvec2 p = uvec2(gl_FragCoord.xy);
#ifdef RASTER
	uvec3 s = surface_at(ivec2(p));
#else
	uint f = field[p.y * extent.x + p.x];
	uvec3 s = uvec3(f & 255u, (f >> 8) & 255u, f >> 16);
#endif
	rgba = uvec4(color_at(s), 255);
}
