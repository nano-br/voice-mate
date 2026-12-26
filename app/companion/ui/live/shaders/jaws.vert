#version 440
#extension GL_GOOGLE_include_directive : require
// A corner of what is inside the mouth: where the jaw and the face take it, and how much light comes in to it. There is
// no light in there but what comes through between the lips.
#include "fur.glsl"
#include "face.glsl"
#include "jaws.glsl"

layout(location = 0) in vec4 place;   // in the head, mouth shut; and how much of the turn of the jaw it goes along with
layout(location = 1) in vec4 normal;  // and how wet it is; -1: the veil that is only there when it is seen from inside; -2: the window
layout(location = 2) in vec4 tone;    // its colour; and how much of the light its neighbours leave it
layout(location = 3) in vec4 old;     // where it was on the face of the small expressions, and how much they move it; or,
                                      // below 0, how much nearer than it is the throat says it is where the fur is
                                      // painted: the neck stands right behind it, and must not show through the mouth.
                                      // Of a tooth: 2 and how far up its crown it is, and which tooth
layout(location = 0) out vec3 lit;    // the light it sends back
layout(location = 1) out vec4 way;    // where it faces; and how wet it is, where the light reaches it
layout(location = 2) out vec3 from;   // towards whoever looks
layout(location = 3) out vec3 where;  // in the head, before anything moved: its grain stays with it
layout(location = 4) out vec2 crown;  // of a tooth: how far up its crown, and which one; of flesh the second is 0, and
                                      // of that veil -1; of the window the first is how near the upper lip it is

const float HALF = 0.19, LONG = 0.24, MIDDLE = 0.33;  // the muzzle from above: half an ellipse
const float SOFT = 0.016;  // how gradually the shade of a lip begins
const float WRAPS = 0.35;  // flesh lets some light through, and has no hard shade
const float MOST = 1.75, LEAST = 0.055;
// Where the light around it comes from, as the camera has it, and how much of it; the lamp comes on top of that.
const vec4 SKY[12] = vec4[](
    vec4(0.0, 0.0, 1.0, 0.13), vec4(-0.50, 0.30, 0.81, 0.10), vec4(0.50, 0.30, 0.81, 0.09), vec4(0.0, 0.60, 0.80, 0.10),
    vec4(-0.80, 0.10, 0.59, 0.05), vec4(0.80, 0.10, 0.59, 0.05), vec4(0.0, -0.45, 0.89, 0.06),
    vec4(-0.45, -0.30, 0.84, 0.04), vec4(0.45, -0.30, 0.84, 0.04), vec4(-0.40, 0.75, 0.53, 0.05),
    vec4(0.40, 0.75, 0.53, 0.05), vec4(0.0, 0.90, 0.44, 0.03));
const float LAMP = 0.30;

vec2 turned(vec2 v, float angle) {
    float c = cos(angle), s = sin(angle);
    return vec2(v.x * c - v.y * s, v.x * s + v.y * c);
}

// How much of the light that comes from there gets in between the lips.
float enters(vec3 p, vec3 to) {
    vec2 at = vec2(p.x / HALF, (p.z - MIDDLE) / LONG), ray = vec2(to.x / HALF, to.z / LONG);
    float q = dot(ray, ray), b = dot(at, ray), left = b * b - q * (dot(at, at) - 1.0);
    if (left <= 0.0) return 1.0;  // it stands out of it
    vec3 out_ = p + to * ((sqrt(left) - b) / q);
    float x = clamp((out_.x / HALF + 1.0) * 8.0, 0.0, 15.999);
    int i = int(x);
    vec2 edge = mix(mouth.window[i].xy, mouth.window[i + 1].xy, x - float(i));
    float opens = smoothstep(0.0, 0.020, edge.x - edge.y);
    return opens * smoothstep(edge.y - SOFT, edge.y + SOFT, out_.y)
         * (1.0 - smoothstep(edge.x - SOFT, edge.x + SOFT, out_.y)) * smoothstep(MIDDLE - 0.05, MIDDLE + 0.05, out_.z);
}

void main() {
    vec3 p = place.xyz, n = normal.xyz, own = pow(tone.rgb, vec3(2.2));
    float angle = mouth.jaw.z * place.w;
    if (old.x > 1.0 || old.y == 0.0) p.y -= mouth.jaw.w * place.w;  // what is hard
    p.yz = mouth.jaw.xy + turned(p.yz - mouth.jaw.xy, angle);
    n.yz = turned(n.yz, angle);
    if (old.w > 0.0) p += old.w * stirred(old.xyz);
    bool hard = old.x > 1.0;
    bool window = normal.w < -1.5, veil = normal.w < 0.0 && !window;
    where = hard || veil || window || old.y == 0.0 ? place.xyz : old.xyz;
    crown = hard ? vec2(old.x - 2.0, old.y) : vec2(tone.r, veil ? -1.0 : window ? 2.0 : 0.0);

    mat3 back = mat3(mouth.head[0].xyz, mouth.head[1].xyz, mouth.head[2].xyz);  // from the room to the head
    vec3 light = vec3(0.0);
    for (int k = 0; k < 12; k++) {
        vec3 to = normalize(back * (SKY[k].x * frame.right.xyz + SKY[k].y * frame.up.xyz + SKY[k].z * frame.back.xyz));
        light += SKY[k].w * enters(p, to) * max(dot(n, to) + WRAPS, 0.0) / (1.0 + WRAPS);
    }
    vec3 lamp = normalize(back * frame.lamp.xyz);
    float reaches = enters(p, lamp);
    light += LAMP * reaches * max(dot(n, lamp) + WRAPS, 0.0) / (1.0 + WRAPS);
    // Between flesh and flesh the light goes from one to the other, and gets redder every time.
    lit = own * (light * MOST + LEAST * vec3(1.3, 0.8, 0.8)) * pow(vec3(tone.a), vec3(0.88, 1.16, 1.16));

    vec4 at = vec4(p, 1.0);
    vec3 to = vec3(dot(mouth.head[0], at), dot(mouth.head[1], at), dot(mouth.head[2], at)) - frame.eye.xyz;
    way = vec4(n, max(normal.w, 0.0) * (0.25 + 0.75 * reaches) * tone.a * tone.a);
    from = -(back * to);
    vec3 cam = vec3(dot(frame.right.xyz, to), dot(frame.up.xyz, to), -dot(frame.back.xyz, to));
    vec2 pixel = frame.middle.xy + frame.back.w * vec2(cam.x, -cam.y) / cam.z;
    // For the fur the skin of a lip is a little farther away than it is, for hairs stand at its edge; but where its inside
    // is seen, the fur on its other side must not show through it. What stands behind the lips says where it is.
    float behind = mouth.box.w;
    if (behind > 0.0) {
        vec3 eye = normalize(from);
        float faces = smoothstep(0.35, 0.70, dot(n, eye))
                    * max(1.0 - smoothstep(0.13, 0.16, abs(p.x)), smoothstep(0.1, 0.3, -sign(p.x) * eye.x));
        behind = old.w < 0.0 ? old.w : hard || veil || old.w == 0.0 ? -0.002 : behind * (1.0 - 1.6 * faces);
    }
    gl_Position = onScreen(pixel, cam.z + behind);
    if (mouth.box.z > 0.0) {
        vec2 inside = 2.0 * (pixel - mouth.box.xy) / mouth.box.z - 1.0;
        gl_Position.xy = vec2(inside.x, -inside.y * frame.clip.x);
    }
}
