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
	// Edge quads can evaluate helper invocations outside a partial last row.
	uvec2 p = uvec2(clamp(ivec2(gl_FragCoord.xy), ivec2(0), ivec2(extent) - 1));
#ifdef RASTER
	uvec3 s = surface_at(ivec2(p));
#else
	uint f = field[p.y * extent.x + p.x];
	uvec3 s = uvec3(f & 255u, (f >> 8) & 255u, f >> 16);
#endif
	rgba = uvec4(color_at(s), 255);
}
