#version 440
#extension GL_GOOGLE_include_directive : require
// A live eye. Light comes in through the cornea, bends, crosses the chamber and gathers on the strands of the iris on
// the side away from the window; the lids throw their shade, a tear shines along the lower one, and the room is
// reflected over it all. The lights stay where they are when the head turns. Over the eye lies the fur of the lids.
#include "fur.glsl"
#include "eyes.glsl"

layout(binding = 2) uniform sampler2D fur;
layout(binding = 3) uniform sampler2D strands;  // of the iris
layout(binding = 4) uniform sampler2D room;     // as a ball reflects it

layout(location = 0) in vec2 pixel;
layout(location = 1) flat in int which;
layout(location = 0) out vec4 colour;

const float IRIS_AT = 0.255, IRIS_RADIUS = 0.967, IRIS_ANGLE = 1.313;  // how deep it lies, how large it is, where it ends
const float BENDS = 0.75;  // what the cornea does to a ray
const vec3 SKIN = vec3(0.070, 0.026, 0.020);   // the edge of a lid: thin, warm and dark, never a black line
const vec3 UNDER = vec3(0.36, 0.085, 0.012);   // the ball under a lid: what shows between two hairs is the lid too
const vec3 BRINK = vec3(0.30, 0.13, 0.05);     // on the screen: a point that the ball fills only in part
const vec3 SHADE = vec3(0.86, 1.0, 1.10);      // what the shadow of a lid takes from every colour

vec3 picture(sampler2D of, vec2 at, float radius) {
    float level = floor(log2(max(256.0 / max(radius, 1.0), 1.0)) + 0.25);
    return pow(textureLod(of, vec2(0.5 + 0.5 * at.x, 0.5 - 0.5 * at.y), level).rgb, vec3(2.2));
}

float edge(vec4 line[8], float x) {
    float at = clamp((x + 1.0) * 15.5, 0.0, 30.999);
    int i = int(at);
    return mix(line[i / 4][i % 4], line[(i + 1) / 4][(i + 1) % 4], at - float(i));
}

vec3 painted(Eye eye, vec3 n, vec3 ray) {
    vec3 ahead = eye.ahead.xyz, across = eye.across.xyz, above = eye.above.xyz;
    float radius = eye.above.w, facing = dot(n, ahead), dn = dot(n, ray);
    vec3 bent = BENDS * ray - (BENDS * dn + sqrt(max(1.0 - BENDS * BENDS * (1.0 - dn * dn), 0.0))) * n;
    bool inside = facing > IRIS_AT;
    vec3 hit = inside ? n + bent * ((IRIS_AT - facing) / min(dot(bent, ahead), -0.05)) : n;
    vec2 e = vec2(dot(hit, across), dot(hit, above)) / IRIS_RADIUS;
    float far = length(e), angle = acos(clamp(facing, -1.0, 1.0));
    float r = inside ? min(far, 1.0) : 1.0 + angle - IRIS_ANGLE;
    vec2 way = e / max(far, 1e-4), window = vec2(eye.lights[0].w, eye.lights[1].w);
    float slant = eye.lights[2].w;

    float pupil = 0.82 * eye.ahead.w, soft = max(0.022, 1.2 / radius);
    vec3 c = picture(strands, way * (0.30 + 0.70 * clamp((r - pupil) / (1.0 - pupil), 0.0, 1.0)) * 0.98, radius);
    vec2 gathers = e + 0.60 * slant * window;
    float gathered = exp(-dot(gathers, gathers) / (2.0 * 0.36 * 0.36));
    float arc = (r - 0.74) / 0.17;
    arc = exp(-arc * arc) * smoothstep(0.15, 1.0, -dot(way, window));
    c *= 0.30 + 0.62 * smoothstep(-0.9, 0.9, -dot(e, window)) + 1.45 * gathered + 1.10 * arc;
    c *= mix(vec3(1.0), vec3(1.10, 1.0, 0.80), clamp(gathered + arc, 0.0, 1.0));
    c = mix(vec3(0.0022, 0.0016, 0.0015), c, smoothstep(pupil - soft, pupil + soft, r));
    vec3 white = mix(vec3(0.030, 0.014, 0.009), vec3(0.36, 0.275, 0.225), smoothstep(1.04, 1.62, r));
    c = mix(c, white, smoothstep(0.93, 1.05, r));
    // From the side the iris ends softly where the cornea does, and the ball in the dark of the lid, not in a cut.
    float within = IRIS_ANGLE - angle, last = radius * (1.0 - sqrt(max(1.0 - dn * dn, 0.0)));
    float brink = smoothstep(0.2, max(2.6, 0.045 * radius), last), keep = 1.0;
    if (inside) keep -= clamp((1.0 - far) * 5.0, 0.0, 1.0) * (1.0 - smoothstep(0.0, max(0.09, 3.0 / radius), within));
    c = mix(vec3(0.022, 0.010, 0.006), c, keep * brink);

    vec3 own = vec3(dot(eye.lids[0].xyz, n), dot(eye.lids[1].xyz, n), dot(eye.lids[2].xyz, n));
    float height = atan(own.y, own.z), over = edge(eye.upper, own.x) - height, under = height - edge(eye.lower, own.x);
    float hidden = max(-over, -under), wide = smoothstep(0.30, 0.92, abs(own.x));
    over -= 0.020 + 0.020 * wide;  // the lids are thick: the ball begins below the one and above the other
    under -= 0.016 + 0.018 * wide;
    float dark = (0.10 + 0.90 * pow(smoothstep(-0.03, 0.50, over), 0.80)) * (0.58 + 0.42 * smoothstep(-0.02, 0.24, under))
               * (1.0 - 0.55 * smoothstep(0.66, 1.0, abs(own.x)));
    c *= pow(vec3(dark), SHADE);
    vec3 there = vec3(dot(eye.lights[0].xyz, n), dot(eye.lights[1].xyz, n), dot(eye.lights[2].xyz, n));
    if (there.z > 0.0) {
        vec3 shine = picture(room, there.xy * min(1.0, 0.985 / max(length(there.xy), 1e-4)), radius);
        float glass = (0.12 + 0.88 * smoothstep(-0.02, 0.20, over)) * smoothstep(-0.05, 0.03, under) * brink;
        c = c * (1.0 - 0.35 * clamp(shine, 0.0, 1.0)) + shine * glass * mix(1.0, 0.55, smoothstep(0.96, 1.10, r));
    }
    c = mix(SKIN, c, smoothstep(-0.012, 0.012, over) * smoothstep(-0.010, 0.010, under));
    float tear = (under - 0.010) / 0.013;
    tear = 0.60 * exp(-tear * tear) * (1.0 - smoothstep(0.45, 1.0, abs(own.x - 0.10)))
         * (0.55 + 0.45 * sin(own.x * 23.0 + 1.3) * sin(own.x * 9.0 + 0.4));
    c += vec3(0.20, 0.175, 0.155) * tear;
    // Under the lids, and darker where they turn away.
    vec3 turned = 0.16 + 0.84 * pow(vec3(clamp(-dn, 0.0, 1.0)), 0.9 * SHADE);
    return mix(c, UNDER * turned, smoothstep(0.03, 0.11, hidden));
}

void main() {
    vec4 hair = texelFetch(fur, ivec2(gl_FragCoord.xy), 0);
    // A lid is thick: the thin places between two of its hairs close, and the eye does not show through it.
    float covers = smoothstep(0.06, 0.62, hair.a), many = 0.0;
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
    colour = vec4(frame.face[3].x * mix(eye, developed(hair.rgb / max(hair.a, 1e-4)), covers), 1.0);
}
