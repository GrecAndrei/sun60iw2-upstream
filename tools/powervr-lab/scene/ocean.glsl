// SPDX-License-Identifier: MIT
// Both mapped shallows and the distant sea use the same world-space waves.
uniform vec4 view;
uniform vec3 camera;
uniform highp samplerCube horizonMap;
const vec3 haze = vec3(0.68, 0.73, 0.71);

vec3 environment(vec3 ray, vec3 field, float aa)
{
    vec3 sky = mix(haze, vec3(.24,.43,.57), smoothstep(-.025,.55,ray.y));
    sky = mix(sky, vec3(.93,.87,.76), field.b);
    vec2 ridge = field.rg * .12;
    vec2 mask = (1. - smoothstep(ridge-aa,ridge+aa,vec2(ray.y))) *
                smoothstep(vec2(0.),vec2(.005),ridge);
    sky = mix(sky,vec3(.59,.66,.68),mask.x*.8);
    return mix(sky,vec3(.48,.59,.61),mask.y*.85);
}

vec3 waterSurface(vec2 p, vec3 eye, vec3 body, float shore, float waveAA)
{
    float t = view.w;
    float bend = sin(dot(p,vec2(1.8,2.7)) + .17*t);
    float a = dot(p, vec2(9.0, 17.0)) + 1.3*t + 2.5*bend;
    float b = dot(p, vec2(-12.0, 8.0)) - t + 1.6*sin(p.y*3.6-.23*t);
    float c = dot(p, vec2(39.0, 19.0)) + 1.8*t + 1.6*sin(b * .36);
    float detail = 1.0 - smoothstep(.28, 1.6, waveAA);
    vec2 slope = (vec2(.025,.038)*cos(a) + vec2(-.021,.015)*cos(b))
               * (1.0 - smoothstep(.7,3.5,waveAA)) + detail*vec2(.024,.012)*cos(c);
    vec3 n = normalize(vec3(-slope.x, 1.0, -slope.y));
    vec3 reflection = reflect(-eye,n);
    float fresnel = .10 + .85 * pow(1.0 - clamp(dot(eye,n), 0.0, 1.0), 4.0);
    vec3 env = environment(reflection,textureLod(horizonMap,reflection,1.6).rgb,.025);
    vec3 col = mix(body, env, fresnel);
    vec3 sun = normalize(vec3(-4.0, 2.002, -2.5));
    float glint = pow(max(0.0,dot(reflection,sun)), 145.0);
    col += vec3(.76,.55,.32) * glint * (.5 + .5*detail);
    float foam = smoothstep(.12,.79, .52*sin(a-1.9*t) + .48*cos(c));
    return mix(col, vec3(.83,.88,.77), shore*(.28+.54*foam));
}

vec3 aerial(vec3 col, float distanceToEye)
{
    return mix(col, haze, smoothstep(4.0, 40.0, distanceToEye) * .94);
}
