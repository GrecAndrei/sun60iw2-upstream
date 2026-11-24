#version 300 es
// SPDX-License-Identifier: MIT
precision highp float;
in vec2 screen;
out vec4 color;
#include "ocean.glsl"
void main()
{
    vec3 fw = normalize(vec3(0.,.52,0.) - camera);
    vec3 right = vec3(view.y,0.,-view.x);
    vec3 up = cross(right,fw);
    vec2 xy = (screen*2.-1.) * vec2(view.z,1.) / 2.85;
    vec3 ray = normalize(fw + right*xy.x + up*xy.y);
    vec3 sun = normalize(vec3(-4.,2.002,-2.5));
    float glow = max(0.,dot(ray,sun));
    vec3 sky = environment(ray,texture(horizonMap,ray).rgb,max(.001, fwidth(ray.y)));
    sky += vec3(.23,.13,.05)*pow(glow,16.) + vec3(.55,.37,.19)*smoothstep(.9994,.99985,glow);
    // Clamp only beyond the fog limit to keep horizon derivatives finite.
    float d = camera.y / max(.009,-ray.y);
    vec2 p = camera.xz + d*ray.xz;
    float waveAA = dot(fwidth(p),vec2(39.,25.));
    vec3 c = sky;
    if (ray.y < 0.) {
#ifdef LEAN_OFFSHORE
        // The open ocean gets a two-band swell. The island mesh keeps full
        // reflections; cross-fade to that exact shader inside its footprint.
        float distanceFromChart = max(abs(p.x)-2.0,abs(p.y)-1.25);
        float offshore = smoothstep(0.,.40,distanceFromChart);
        vec2 bands = abs(fract(vec2(dot(p,vec2(1.25,2.8))+.16*view.w,
                                    dot(p,vec2(-1.4,.92))-.13*view.w))-.5)*2.;
        float ripple = (bands.x*bands.y-.25)*(1.-smoothstep(.55,2.7,waveAA));
        float grazing = 1.-clamp(-ray.y,0.,1.);
        float f = .10+.85*(grazing*grazing)*(grazing*grazing);
        vec3 sea = mix(vec3(10.,42.,59.)/255.,haze,f);
        float gleam = max(0.,dot(vec3(ray.x,-ray.y,ray.z),sun));
        gleam *= gleam; gleam *= gleam; gleam *= gleam; gleam *= gleam;
        sea += vec3(.065,.082,.093)*ripple + vec3(.39,.26,.14)*gleam*(.47+ripple);
        if (offshore < 1.)
            sea = mix(waterSurface(p,-ray,vec3(10.,42.,59.)/255.,0.,waveAA),sea,offshore);
#else
        vec3 sea = waterSurface(p,-ray,vec3(10.,42.,59.)/255.,0.,waveAA);
#endif
        c = mix(aerial(sea,d),sky,smoothstep(-.002,0.,ray.y));
    }
    color = vec4(c,1.);
}
