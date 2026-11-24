#version 300 es
// SPDX-License-Identifier: MIT
precision highp float;
layout(location=0) in vec2 uv;
uniform highp sampler2D heightMap;
uniform vec3 camera;
uniform vec4 view;
out vec3 world;
out vec2 coord;

void main()
{
    // UVs at the first/last lattice point address texel centres.
    coord = (uv * 255.0 + 0.5) / 256.0;
    float h = textureLod(heightMap, coord, 0.0).r;
    world = vec3((uv.x - 0.5) * 4.0, max(0.0, h - 96.0 / 255.0) * 1.22,
                 (uv.y - 0.5) * 2.5);
    vec3 forward = normalize(vec3(0.0, 0.52, 0.0) - camera);
    // cross(forward, up) points in +X when the camera is at +Z.
    vec3 right = vec3(view.y, 0.0, -view.x);
    vec3 up = cross(right, forward);
    vec3 p = world - camera;
    float depth = dot(p, forward);
    // Perspective projection, near 0.1, far 16; no CPU matrix per vertex.
    gl_Position = vec4(dot(p, right) * 2.85 / view.z, dot(p, up) * 2.85,
                       (16.1 * depth - 3.2) / 15.9, depth);
}
