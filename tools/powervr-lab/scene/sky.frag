#version 300 es
// SPDX-License-Identifier: MIT
precision highp float;
in vec2 screen;
out vec4 color;
void main()
{
    vec3 c = mix(vec3(0.043,0.092,0.124), vec3(0.36,0.45,0.46), smoothstep(0.,1.,screen.y));
    vec2 glow = (screen - vec2(0.22,0.92)) * vec2(1.35,1.);
    c += vec3(0.20,0.13,0.07) * exp(-3.0 * dot(glow,glow));
    color = vec4(c,1.0);
}
