#version 440
#extension GL_GOOGLE_include_directive : require
// An eye with somebody behind it, as in an animated film. The iris lies right under the surface and is lit from across,
// where the light that comes in through the cornea ends up. The lids are thick: they throw their shade over the ball,
// lie on it, and their short fur hangs over it a little. One small light is reflected and nothing else: with a whole
// room in it, it would be a ball of glass. Around it lies the fur, as it was painted.
#include "fur.glsl"
#include "eyes.glsl"
#include "coat.glsl"

layout(binding = 4) uniform sampler2D strands;  // of the iris: only how much lighter or darker each of them is

layout(location = 0) in vec2 pixel;
layout(location = 1) flat in int which;
layout(location = 0) out vec4 colour;

const float IRIS = 1.04;   // where the iris ends, in radians from where the eye looks
const float SHELL = 0.90;  // and how deep it lies: it is a shell of this radius
const float BENDS = 0.75;  // what the cornea does to a ray
const vec3 BLACK = vec3(0.0065, 0.0036, 0.0028);  // the pupil,
const vec3 INNER = vec3(0.070, 0.020, 0.005);     // the iris around it,
const vec3 MOST = vec3(0.160, 0.046, 0.009);      // most of it,
const vec3 LAST = vec3(0.030, 0.009, 0.003);      // where it ends,
const vec3 GOLD = vec3(0.860, 0.278, 0.034);      // and what the light that gathers in it adds
const vec3 DIM = vec3(0.050, 0.022, 0.014);       // the white of the eye beside it,
const vec3 WHITE = vec3(0.460, 0.350, 0.290);     // and farther away
const vec3 HIGH = vec3(0.034, 0.0150, 0.0100);    // the bare skin of the upper lid, almost black: at its fur,
const vec3 LASHES = vec3(0.011, 0.0055, 0.0045);  // and where it lies on the ball, in its own shade
const vec3 LOW = vec3(0.070, 0.0310, 0.0200);     // that of the lower one, that looks up,
const vec3 MOIST = vec3(0.026, 0.0125, 0.0100);   // and where it is wet
const vec3 REDS = vec3(0.120, 0.0110, 0.0010);    // the hairs that hang over it: those of the face, in the shade
const vec3 UNDER = vec3(0.420, 0.038, 0.0010);    // the ball under a lid: what shows between two hairs is the lid too
const vec3 ROOTS = vec3(0.620, 0.070, 0.0060);    // and far from its edge, where it has come down from: its fur in the light
const vec3 BRINK = vec3(0.30, 0.13, 0.05);        // on the screen: a point that the ball fills only in part
const vec3 SHADE = vec3(0.86, 1.0, 1.10);         // what a shadow takes from every colour

float light(vec2 at, float radius) {  // of a strand, in a copy of the picture that goes with an iris this large
    float level = floor(log2(max(256.0 / max(radius, 1.0), 1.0)) + 0.25);
    vec3 c = pow(textureLod(strands, vec2(0.5 + 0.5 * at.x, 0.5 - 0.5 * at.y), level).rgb, vec3(2.2));
    return dot(c, vec3(0.30, 0.59, 0.11));
}

float edge(vec4 line[8], float x) {
    float at = clamp((x + 1.0) * 15.5, 0.0, 30.999);
    int i = int(at);
    return mix(line[i / 4][i % 4], line[(i + 1) / 4][(i + 1) % 4], at - float(i));
}

float chance(float x) { return fract(sin(x * 91.3458) * 47453.5453); }

// The short fur of a lid that hangs over the ball: how much of it there is `off` from its edge, and how light it is.
// It is what breaks the line, for no eye was ever cut out with scissors.
vec2 fringe(float x, float off, float seed, float longest) {
    const float EVERY = 0.034;
    vec2 most = vec2(0.0);
    if (off < -0.02 || off > longest) return most;
    float cell = floor(x / EVERY);
    for (int k = -2; k <= 2; k++) {
        float id = cell + float(k), c = chance(id * 2.3 + seed + 7.7);
        float root = (id + 0.5 + 0.7 * (chance(id * 1.7 + seed + 3.1) - 0.5)) * EVERY;
        float along = off / (longest * (0.45 + 0.55 * chance(id + seed)));
        float at = root + (0.55 * root + 0.40 * (c - 0.5)) * off;
        float wide = 0.70 * EVERY * (1.0 - clamp(along, 0.0, 1.0));
        float much = (1.0 - smoothstep(0.30 * wide, wide + 0.004, abs(x - at))) * (1.0 - smoothstep(0.55, 1.0, along));
        if (much > most.x) most = vec2(much, 0.55 + 0.45 * c);
    }
    return most;
}

// The iris, the pupil in it and the white around it, before anything lies over them.
vec3 looks(Eye eye, vec3 n, vec3 ray) {
    float radius = eye.above.w, dn = dot(n, ray);
    vec3 bent = BENDS * ray - (BENDS * dn + sqrt(max(1.0 - BENDS * BENDS * (1.0 - dn * dn), 0.0))) * n;
    float b = dot(bent, n);
    vec3 hit = normalize(n + bent * (-b - sqrt(max(b * b - 1.0 + SHELL * SHELL, 0.0))));
    vec2 e = vec2(dot(hit, eye.across.xyz), dot(hit, eye.above.xyz)), way = e / max(length(e), 1e-4);
    float r = acos(clamp(dot(hit, eye.ahead.xyz), -1.0, 1.0)) / IRIS;
    float pupil = eye.ahead.w, soft = max(0.075, 1.3 / (radius * IRIS));
    float t = clamp((r - pupil) / (1.0 - pupil), 0.0, 1.0);

    vec3 c = mix(mix(INNER, MOST, smoothstep(0.0, 0.42, t)), LAST, smoothstep(0.52, 1.0, t));
    vec2 on = way * min(r, 1.0), gathers = on + 0.55 * eye.window.xy;
    float gathered = exp(-dot(gathers, gathers) / (2.0 * 0.36 * 0.36)) * (1.0 - 0.55 * smoothstep(0.80, 1.0, r));
    c *= 0.70 + 0.40 * smoothstep(0.7, -0.9, dot(on, eye.window.xy));
    c += GOLD * gathered * smoothstep(0.0, 0.25, t);
    vec2 strand = way * (0.30 + 0.62 * t) * 0.98;
    c *= mix(1.0, clamp(light(strand, radius) / max(light(strand, 0.10 * radius), 1e-3), 0.35, 2.0), 0.50);
    c = mix(BLACK, c, smoothstep(pupil - soft, pupil + soft, r));
    return mix(c, mix(DIM, WHITE, smoothstep(1.08, 1.45, r)), smoothstep(0.95, 1.05, r));
}

vec3 painted(Eye eye, vec3 n, vec3 ray) {
    // From the edge of the upper lid down, and from that of the lower one up. The ball begins below the one and above
    // the other, for both are thick.
    vec3 own = vec3(dot(eye.lids[0].xyz, n), dot(eye.lids[1].xyz, n), dot(eye.lids[2].xyz, n));
    float height = atan(own.y, own.z), past = edge(eye.upper, own.x) - height, above = height - edge(eye.lower, own.x);
    float aside = abs(own.x), corners = smoothstep(0.30, 0.92, aside);
    float inner = smoothstep(0.55, 0.98, -eye.across.w * own.x);  // the corner at the nose is a dark point
    float thick = 0.092 + 0.026 * corners + 0.050 * inner, thin = 0.066 + 0.014 * corners + 0.030 * inner;
    float over = past - thick, under = above - thin;

    vec3 c = looks(eye, n, ray);
    float dark = (0.10 + 0.90 * smoothstep(-0.04, 0.50, over)) * (0.66 + 0.34 * smoothstep(-0.02, 0.22, under))
               * (1.0 - 0.72 * smoothstep(0.62, 0.97, aside));
    c *= pow(vec3(dark), SHADE);

    // The one light: a window more than a lamp, so it is no disc. Of an eye that looks away only an upright line is
    // left, and a light as thin as that would be the pupil of a cat: it fades.
    vec3 lit = vec3(eye.lids[0].w, eye.lids[1].w, eye.lids[2].w), off = n - lit;
    vec2 at = abs(vec2(dot(off, normalize(vec3(lit.z, 0.0, -lit.x))), off.y / max(sqrt(1.0 - lit.y * lit.y), 0.3)));
    float fine = max(0.032, 1.2 / eye.above.w), d = pow(pow(1.10 * at.x, 2.5) + pow(0.92 * at.y, 2.5), 0.4);
    float open = smoothstep(-0.02, 0.05, over) * smoothstep(-0.02, 0.05, under);
    open *= smoothstep(0.30, 0.56, -dot(eye.ahead.xyz, ray));
    c = mix(c, vec3(1.0, 0.975, 0.94), 0.93 * open * (1.0 - smoothstep(0.108 - fine, 0.108 + fine, d)));

    vec3 upper = mix(HIGH, LASHES, smoothstep(0.10, 0.85, past / thick));
    vec3 lower = mix(LOW, MOIST, smoothstep(0.05, 0.95, above / thin));
    c = mix(mix(lower, upper, smoothstep(-0.12, 0.12, above - past)), c,
            smoothstep(-0.020, 0.020, over) * smoothstep(-0.014, 0.014, under));
    float tear = (under - 0.006) / 0.014;
    c += vec3(0.055, 0.042, 0.034) * exp(-tear * tear) * (1.0 - smoothstep(0.15, 0.70, abs(own.x - 0.10)));
    vec2 hairs = fringe(own.x, past, 1.0, 0.125);
    c = mix(c, REDS * hairs.y, 0.85 * hairs.x);
    hairs = fringe(own.x, above, 40.0, 0.070);
    c = mix(c, REDS * hairs.y, 0.85 * hairs.x);
    // Under the lids, and darker where they turn away.
    vec3 turned = 0.16 + 0.84 * pow(vec3(clamp(-dot(n, ray), 0.0, 1.0)), 0.9 * SHADE);
    float beyond = max(-past, -above), away = smoothstep(0.25, 0.65, beyond);
    vec3 lid = mix(HIGH, UNDER, smoothstep(0.08 + 0.20 * inner, 0.22 + 0.60 * inner, beyond));
    lid = mix(lid * turned, ROOTS * mix(turned, vec3(1.0), 0.45), away);
    return mix(c, lid, smoothstep(0.03, 0.11, beyond));
}

void main() {
    ivec2 at = ivec2(gl_FragCoord.xy);
    vec4 hair = texelFetch(fur, at, 0);
    // A lid is thick: the thin places between two of its hairs close, and the eye does not show through it.
    float covers = smoothstep(0.02, 0.90, hair.a), many = 0.0;
    vec3 sum = vec3(0.0);
    for (int k = 0; k < 4; k++) {
        vec3 place, ray;
        float far;
        if (!meets(both.eyes[which], pixel + 0.5 * vec2(k & 1, k >> 1) - 0.25, place, ray, far)) continue;
        many += 1.0;
        if (covers < 0.999) sum += painted(both.eyes[which], place, ray);
    }
    if (many == 0.0) discard;
    vec3 eye = mix(BRINK, pow(max(sum / many, 0.0), vec3(1.0 / 2.2)), many / 4.0);
    if (covers > 0.0) eye = mix(eye, furred(hair), covers);
    colour = vec4(frame.face[3].x * eye, 1.0);
}
