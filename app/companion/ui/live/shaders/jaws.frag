#version 440
#extension GL_GOOGLE_include_directive : require
// Teeth, gums, palate and tongue: wet, and rougher the nearer one looks.
#include "fur.glsl"

layout(location = 0) in vec3 lit;
layout(location = 1) in vec4 way;
layout(location = 2) in vec3 from;
layout(location = 3) in vec3 where;
layout(location = 4) in vec2 crown;
layout(location = 0) out vec4 colour;

const float GRAIN = 420.0;  // of the skin: so many bumps for each unit
const float STREAKS = 420.0, LINES = 1200.0;  // and of the teeth
// The mouth is dark as far as the one, and open to both sides from the other; and that begins farther back the more it is
// seen from the side. At its very front one always looks through: there is no edge where the dark would end.
const vec2 DARK = vec2(0.38, 0.53), FRONT = vec2(0.49, 0.565), ASIDE = vec2(0.55, 0.85);
const float HARDLY = 8.0 / 255.0;  // what nobody sees, but says that there is a mouth: no light behind the fox comes in there

float chance(vec3 at) {
    uvec3 q = uvec3(ivec3(floor(at)) + 4096);
    uint n = q.x * 1597334677u ^ q.y * 3812015801u ^ q.z * 2798796415u;
    n = (n ^ (n >> 15)) * 2246822519u;
    return float((n ^ (n >> 13)) & 65535u) / 65535.0;
}

float bumps(vec3 at) {
    vec3 i = floor(at), f = at - i;
    f = f * f * (3.0 - 2.0 * f);
    float low = mix(mix(chance(i), chance(i + vec3(1, 0, 0)), f.x), mix(chance(i + vec3(0, 1, 0)), chance(i + vec3(1, 1, 0)), f.x), f.y);
    i.z += 1.0;
    float high = mix(mix(chance(i), chance(i + vec3(1, 0, 0)), f.x), mix(chance(i + vec3(0, 1, 0)), chance(i + vec3(1, 1, 0)), f.x), f.y);
    return mix(low, high, f.z);
}

// The enamel of a tooth: streaks from the gum to the tip, yellower where it leaves the gum, and clearer at its tip and its
// edges, where some of the light goes through. `rough` is how uneven it is there, for its shine.
vec3 enamel(vec3 c, float facing, float per, out float rough) {
    float up = clamp(crown.x, 0.0, 1.0), which = 3.7 * crown.y;
    vec3 at = where * vec3(1.0, 0.09, 1.0);
    float broad = smoothstep(1.0, 2.5, per / STREAKS) * (bumps(at * STREAKS + which) - 0.5);
    float fine = smoothstep(1.0, 2.5, per / LINES) * (bumps(at * LINES + which) - 0.5);
    float cloud = bumps(where * 230.0 + which) - 0.5;
    rough = broad + 0.7 * fine;
    c *= 1.0 + 0.22 * broad + 0.18 * fine;
    c *= mix(vec3(1.0), vec3(1.02, 0.86, 0.66), 0.55 * (1.0 - smoothstep(0.0, 0.50 + 0.35 * cloud, up)));
    float clear = clamp(smoothstep(0.66, 1.0, up) + 0.6 * pow(1.0 - facing, 2.0), 0.0, 1.0);
    return mix(c, c * vec3(0.72, 0.78, 0.84), 0.55 * clear);
}

void main() {
    if (crown.y < -0.5) {  // the veil: dark; and from the side, where one looks through between the teeth, less and less
        vec3 eye = normalize(from);
        float faces = -dot(normalize(way.xyz), eye);
        if (faces <= 0.0) discard;
        vec2 ends = mix(FRONT, DARK, smoothstep(ASIDE.x, ASIDE.y, abs(eye.x)));
        colour = vec4(0.0, 0.0, 0.0, max(1.0 - smoothstep(ends.x, ends.y, where.z), HARDLY * smoothstep(0.0, 0.08, abs(where.x))));
        return;
    }
    vec3 n = normalize(way.xyz), to = normalize(from), lamp = frame.lamp.x * vec3(frame.bones[9].x, frame.bones[9].y, frame.bones[9].z)
         + frame.lamp.y * frame.bones[10].xyz + frame.lamp.z * frame.bones[11].xyz;
    if (dot(n, to) < 0.0) n = -n;
    // Flesh has a grain. From afar it is too fine to be seen, and would only flicker.
    float per = frame.back.w / dot(frame.back.xyz, frame.eye.xyz), shows = smoothstep(1.2, 3.0, per / GRAIN);
    float rough = 0.0, wet = way.w;
    vec3 c = lit;
    bool hard = crown.y > 0.5;
    if (hard) {
        c = enamel(c, max(dot(n, to), 0.0), per, rough);
    } else if (shows > 0.0) {
        rough = shows * (bumps(where * GRAIN) - 0.5);
        c *= 1.0 + 0.34 * rough;
    }
    vec3 half_ = normalize(normalize(lamp) + to);
    float hits = max(dot(n, half_) + 0.05 * rough, 0.0);
    c += wet * (hard ? 0.42 * pow(hits, 90.0) + 0.12 * pow(hits, 14.0) : 0.30 * pow(hits, 42.0) + 0.10 * pow(hits, 10.0))
         * vec3(1.0, 0.94, 0.90);
    c += wet * 0.045 * pow(1.0 - max(dot(n, to), 0.0), 3.0) * lit * 6.0;
    colour = vec4(frame.face[3].x * pow(clamp(c, 0.0, 1.0), vec3(1.0 / 2.2)), 1.0);
}
