#version 300 es
// SPDX-License-Identifier: MIT
precision highp float;
uniform highp sampler2D surfaceMap;
#ifdef SEPARATE_ELEVATION
uniform highp sampler2D heightMap;
#endif
in vec3 world;
in vec2 coord;
out vec4 color;
#include "ocean.glsl"

void main()
{
    vec4 m = texture(surfaceMap,coord);
#ifdef SEPARATE_ELEVATION
    float h = texture(heightMap,coord).r * 255.0;
#else
    float h = m.a * 255.0;
#endif
    float aa = max(.45, fwidth(h));
    float waveAA = dot(fwidth(world.xz),vec2(39.,25.));
    vec3 delta = camera-world;
    float d = length(delta);
    vec3 c = m.rgb;
    if (h < 96.0 + aa) {
        float shore = smoothstep(82.0,95.5,h);
        vec3 sea = waterSurface(world.xz,delta/d,c,shore,waveAA);
        c = mix(sea,c,smoothstep(96.0-aa,96.0+aa,h));
    }
    color = vec4(aerial(c,d),1.);
}
