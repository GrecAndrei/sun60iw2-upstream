#version 300 es
// SPDX-License-Identifier: MIT
precision highp float;
uniform highp sampler2D surfaceMap;
uniform vec3 camera;
in vec3 world;
in vec2 coord;
out vec4 color;

void main()
{
    vec4 m = texture(surfaceMap, coord);
    vec2 xz = m.rg * 2.0 - 1.0;
    vec3 n = normalize(vec3(xz.x, sqrt(max(0.001, 1.0 - dot(xz,xz))), xz.y));
    float h = m.a * 255.0;
    vec3 sun = normalize(vec3(-0.62, 0.66, -0.42));
    vec3 eye = normalize(camera - world);
    // Filtered bathymetry through the water, then sandstone, lichen and snow.
    vec3 sea = mix(vec3(0.016,0.12,0.19), vec3(0.10,0.52,0.53), smoothstep(10.0,94.0,h));
    float wave = sin(world.x * 54.0 + world.z * 91.0 + 1.8 * sin(world.z * 17.0));
    float ripple = (0.5 + 0.5 * wave) * (1.0 - smoothstep(0.35, 1.6, fwidth(world.z) * 91.0));
    sea += vec3(0.07,0.10,0.10) * ripple * ripple;
    sea += vec3(0.17,0.21,0.22) * pow(1.0 - eye.y, 3.0);
    vec3 land = mix(vec3(0.88,0.71,0.46), vec3(0.31,0.55,0.38), smoothstep(98.0,134.0,h));
    land = mix(land, vec3(0.20,0.38,0.30), smoothstep(135.0,168.0,h));
    land = mix(land, vec3(0.60,0.40,0.30), smoothstep(165.0,208.0,h));
    land = mix(land, vec3(0.95,0.85,0.67), smoothstep(201.0,233.0,h + 5.0 * n.x));
    float diff = max(0.0, dot(n,sun));
    land *= (vec3(0.52,0.63,0.71) + diff * vec3(0.77,0.66,0.48)) * m.b;
    float width = max(0.45, fwidth(h));
    float shore = 1.0 - smoothstep(width, width + 1.5, abs(h - 95.0));
    vec3 c = mix(sea, land, smoothstep(95.0-width,95.0+width,h));
    c = mix(c, vec3(0.91,0.90,0.72), shore * 0.75);
    color = vec4(c, 1.0);
}
