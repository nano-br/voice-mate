#version 440
// The room of the fox: two soft lights that drift, a floor, and the sound itself, travelling. What the
// fox says goes out from it in rings; what the person says comes in.

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float time;
    float dark;
    float shift;      // how far the newest sample has travelled, 0..1
    vec2 size;        // of the window
    vec2 centre;      // of the fox, 0..1
    float reach;      // of the fox, in heights of the window
    float floorLine;  // where it sits, 0..1
    vec4 base;
    vec4 lightA;
    vec4 lightB;
    mat4 wavesOut;    // the last 16 samples of its voice, the newest first
    mat4 wavesIn;
};

float hash(vec2 p) {
    return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453);
}

float wave(mat4 samples, float at) {
    float i = clamp(at, 0.0, 14.999);
    int a = int(i);
    // QMatrix4x4 takes its numbers row by row; GLSL asks for the column first
    float from = samples[a % 4][a / 4], to = samples[(a + 1) % 4][(a + 1) / 4];
    return mix(from, to, smoothstep(0.0, 1.0, i - float(a)));
}

float lobe(vec2 p, vec2 at, float tight) {
    vec2 d = p - at;
    return exp(-dot(d, d) * tight);
}

void main() {
    vec2 aspect = vec2(size.x / size.y, 1.0);
    vec2 p = (qt_TexCoord0 - centre) * aspect;
    float t = time * 0.16;
    vec2 q = p + 0.10 * vec2(sin(t * 1.7 + p.y * 3.1), cos(t * 1.3 + p.x * 2.7));

    vec3 c = base.rgb;
    float much = mix(0.50, 0.42, dark);
    c = mix(c, lightA.rgb, clamp(lobe(q, vec2(-0.24, -0.10) + 0.05 * vec2(sin(t), cos(t * 0.8)), 3.0) * much, 0.0, 1.0));
    c = mix(c, lightB.rgb, clamp(lobe(q, vec2(0.28, 0.04) + 0.06 * vec2(cos(t * 0.9), sin(t * 1.1)), 2.6) * much * 0.9, 0.0, 1.0));

    // a glow behind the fox, so that its fur stands out
    c = mix(c, mix(lightA.rgb, lightB.rgb, 0.45), lobe(p, vec2(0.0, -0.04), 5.5 / max(reach, 0.2)) * mix(0.30, 0.34, dark));

    // the floor catches the light around the fox
    vec2 off = vec2(p.x * 1.55 / max(reach, 0.2) * 0.5, (qt_TexCoord0.y - floorLine) * 6.5);
    float pool = exp(-dot(off, off));
    c = mix(c, mix(lightA.rgb, vec3(1.0), 0.35), pool * mix(0.28, 0.15, dark));

    // the sound
    float r = length(p * vec2(1.0, 1.04));
    float way = (r - reach * 0.42) / 0.85;  // 0 at the fox, 1 far away
    if (way > 0.0 && way < 1.0) {
        float fade = smoothstep(0.0, 0.10, way) * pow(1.0 - way, 1.6);
        float outward = pow(wave(wavesOut, way * 15.0 - shift), 1.5);
        float inward = pow(wave(wavesIn, (1.0 - way) * 15.0 - shift), 1.5);
        vec3 light = mix(mix(lightA.rgb, lightB.rgb, 0.5), vec3(1.0), mix(0.0, 0.25, dark));
        c = mix(c, light, clamp((outward * 0.34 + inward * 0.30) * fade, 0.0, 0.5));
    }

    c *= 1.0 - mix(0.05, 0.36, dark) * smoothstep(0.42, 1.30, length(p));
    c += (hash(gl_FragCoord.xy + fract(time)) - 0.5) / 150.0;  // no bands in the soft gradients
    fragColor = vec4(c, 1.0) * qt_Opacity;
}
