#version 440
#extension GL_GOOGLE_include_directive : require
// How every tuft is bent, where that takes it in this picture, and in which light: one pixel for each of them. What
// comes out is read by tuft.vert, three times for each tuft.
#include "fur.glsl"

layout(std140, binding = 1) uniform Bends {  // what bends (fur.py), and the lids (lids.py): first the left one
    vec4 finds[8];   // of each part: where its forms would begin for the first tuft of all, how many texels there are
                     // for each tuft, the first of its numbers in `much`, and which lid it is, -1 for none
    vec4 much[32];   // how much there is of each form, one part after the other
    vec4 lids[28];   // each: three rows from the head to where the lids see it (to the corner, up and ahead), and the
                     // middle of the ball; three rows back, and how far the corners hang; and from one corner to the
                     // other, how far the lower one would go past the upper, in radians
} bends;

layout(binding = 2) uniform sampler2D places;  // the tables of fur.py
layout(binding = 3) uniform sampler2D shapes;
layout(binding = 4) uniform sampler2D tones;
layout(binding = 5) uniform sampler2D forms;

layout(location = 0) out vec4 place;   // pixels to the right and down, how far away, and how much farther where it ends
layout(location = 1) out vec4 shape;   // from its middle to its end in pixels, half its width, how much farther its side is
layout(location = 2) out vec4 colour;  // and how much it covers

const float ENDS = 2.0;  // spreads from the middle, where nothing of it is left (tuft.frag)
const float LOW = 0.16;  // under this height the floor, which the fox itself darkens, takes light from it too
const vec3 TAKEN = vec3(0.50, 0.64, 0.62);  // and that much: least of the red, or orange fur would turn green
const vec2 EYE = vec2(0.228, 1.318);  // the middle of the left one, on a face at rest

vec3 turned(vec3 axis, vec3 v) {  // `axis`: the last three numbers of a turn whose first is not below 0
    float w = sqrt(max(0.0, 1.0 - dot(axis, axis)));
    return v + 2.0 * cross(axis, cross(axis, v) + w * v);
}

float bell(vec3 a, vec3 centre, vec3 size) {
    vec3 d = (a - centre) / size;
    return exp(-dot(d, d));
}

// How far the face moves a point of the head. What gathers somewhere also stands out there: a cheek under an eye
// that smiles.
vec3 expression(vec3 p) {
    float smile = frame.face[0].x, sorry = frame.face[0].y, press = frame.face[0].z, cheeks = frame.face[0].w;
    float full = frame.face[1].x, drawn = frame.face[1].y, lift = frame.face[1].z;
    float plead = frame.face[2].y, frown = frame.face[2].z, swell = frame.face[2].w;
    float up = p.x > 0.0 ? frame.face[1].w : frame.face[2].x;  // the brow of this side
    vec3 a = vec3(abs(p.x), p.yz);
    float side = p.x < 0.0 ? -1.0 : 1.0;
    float corner = bell(a, vec3(0.175, 1.080, 0.56), vec3(0.075, 0.070, 0.16));
    float hangs = bell(a, vec3(0.185, 1.075, 0.54), vec3(0.110, 0.090, 0.20));  // and more of the lip when it is sorry
    float pad = bell(a, vec3(0.085, 1.075, 0.70), vec3(0.080, 0.050, 0.16));
    float chin = bell(a, vec3(0.0, 0.985, 0.64), vec3(0.13, 0.060, 0.20));
    float cheek = bell(a, vec3(0.27, 1.17, 0.36), vec3(0.13, 0.09, 0.22));
    float jowl = bell(a, vec3(0.300, 1.075, 0.38), vec3(0.150, 0.110, 0.28));
    float ruff = bell(a, vec3(0.610, 1.120, 0.17), vec3(0.200, 0.160, 0.36));  // the long fur that ends the face
    float snout = bell(a, vec3(0.0, 1.165, 0.72), vec3(0.150, 0.100, 0.26));
    float below = a.y < 1.495 ? 0.060 : 0.140;  // the brows, and the skin over them that gives way, or it would fold
    vec2 eye = a.xy - EYE;
    float off = smoothstep(0.120, 0.185, length(eye));  // but not the rim of the eye: only the lids move it
    float inner = off * bell(a, vec3(0.135, 1.495, 0.40), vec3(0.075, below, 0.25));
    float outer = off * bell(a, vec3(0.262, 1.495, 0.33), vec3(0.085, below, 0.25));
    vec3 d = corner * (smile * vec3(0.012, 0.032, -0.010) + press * vec3(0.006, 0.0, 0.0));
    d.y += hangs * 0.036 * sorry;
    d += press * (pad * vec3(0.004, -0.004, 0.010) + chin * vec3(0.0, 0.010, 0.006));
    d += pad * cheeks * vec3(0.012, 0.008, -0.008);
    d += cheek * (cheeks * vec3(0.012, 0.054, 0.040) + smile * vec3(0.0, 0.012, 0.010));
    d += jowl * (full * vec3(0.044, 0.006, 0.034) + drawn * vec3(-0.010, -0.060, -0.021));
    d += ruff * (cheeks * vec3(0.010, 0.040, 0.0) + full * vec3(0.040, 0.004, 0.0) + drawn * vec3(-0.012, -0.041, 0.0));
    d += drawn * chin * vec3(0.0, -0.021, -0.004);
    d.y += snout * 0.020 * lift;
    d.y += inner * (0.044 * up + 0.080 * plead - 0.050 * frown) + outer * (0.072 * up - 0.030 * plead + 0.012 * frown);
    d.x -= inner * (0.016 * plead + 0.024 * frown);
    // The eyes grow when something amazes it, and push the fur around them away.
    d.xy += swell * 0.13 * (1.0 - smoothstep(0.125, 0.245, length(eye))) * eye;
    d = vec3(side * d.x, d.y, d.z * frame.lamp.w);
    return vec3(dot(frame.tilt[0].xyz, d), dot(frame.tilt[1].xyz, d), dot(frame.tilt[2].xyz, d));
}

vec4 texel(int n) { return texelFetch(forms, ivec2(n & 1023, n >> 10), 0); }

vec2 around(vec2 v, float angle) {
    float c = cos(angle), s = sin(angle);
    return vec2(v.x * c - v.y * s, v.x * s + v.y * c);
}

// A lid slides over the ball of its eye. `pushed` is what the face does to this tuft, and `own` leads from where it
// hangs to its middle; the last number is 1 on the lower lid. lids.py does the same for the edges.
void slide(int first, vec3 pushed, vec4 own, inout vec3 place, inout vec4 turn) {
    vec4 a = bends.lids[first], b = bends.lids[first + 1], c = bends.lids[first + 2];
    vec3 ball = vec3(a.w, b.w, c.w), from = place - ball;
    vec3 was = vec3(dot(a.xyz, from), dot(b.xyz, from), dot(c.xyz, from));
    vec3 now = was + vec3(dot(a.xyz, pushed), dot(b.xyz, pushed), dot(c.xyz, pushed));
    // A cheek that rises takes the lower lid up with it, over the ball and not away from it.
    float hugs = min(sqrt(max(0.0, dot(was, was) - dot(now.xy, now.xy))), now.z);
    now.z = mix(hugs, now.z, smoothstep(0.95, 1.45, length(was.xy)));
    if (own.w > 0.5) {  // the lower one stops where it meets the upper one: the line of the lashes stays, an arch
        float at = clamp(now.x / length(now) * 15.5 + 15.5, 0.0, 30.999);
        int i = int(at), row = first + 6;
        float past = mix(bends.lids[row + i / 4][i % 4], bends.lids[row + (i + 1) / 4][(i + 1) % 4], at - float(i));
        now.yz = around(now.yz, past * (1.0 - smoothstep(0.60, 1.30, was.y < 0.0 ? length(was.xy) : 0.0)));
    }
    // It leans around the ball, the more the nearer to its edge, and its far end stays in the face.
    a = bends.lids[first + 3], b = bends.lids[first + 4], c = bends.lids[first + 5];
    float leans = -a.w * (1.0 - smoothstep(1.02, 1.50, length(now.xy)));
    now.xy = around(now.xy, leans);
    vec3 axis = sin(0.5 * leans) * normalize(vec3(a.z, b.z, c.z));
    float w = cos(0.5 * leans);
    turn = vec4(w * turn.xyz + turn.w * axis + cross(axis, turn.xyz), w * turn.w - dot(axis, turn.xyz));
    if (turn.w < 0.0) turn = -turn;
    place = ball + vec3(dot(a.xyz, now), dot(b.xyz, now), dot(c.xyz, now)) + turned(turn.xyz, own.xyz);
}

// A byte that stands for something between -1 and 1: 128 is nothing.
vec4 signed(vec4 x) { return x * (255.0 / 127.0) - 128.0 / 127.0; }

void main() {
    ivec2 at = ivec2(gl_FragCoord.xy), down = ivec2(0, int(frame.eye.w));
    vec4 here = texelFetch(places, at, 0), old = texelFetch(shapes, at + 2 * down, 0);
    vec4 carried = texelFetch(tones, at, 0), joint = frame.joints[int(carried.w * 255.0 + 0.5)];
    vec3 pushed = old.w > 0.5 ? expression(old.xyz) : vec3(0.0), axis = vec3(0.0);
    if (joint.w > 0.5) {  // the middle form, and some of each of the others
        vec4 find = bends.finds[int(joint.w) - 1];
        int each = int(find.y), first = int(find.x) + (at.x + at.y * 1024) * each, count = (each - 1) / 2;
        vec4 turn = texel(first);
        for (int k = 0; k < count; k++) {
            int number = int(find.z) + k;
            float much = bends.much[number / 4][number % 4];
            here += much * texel(first + 1 + 2 * k);
            turn += much * texel(first + 2 + 2 * k);
        }
        here.w = clamp(here.w, 0.0, 1.0);
        turn = normalize(turn);
        if (turn.w < 0.0) turn = -turn;
        if (find.w > -0.5) {
            slide(14 * int(find.w), pushed, texel(first + each - 1), here.xyz, turn);
            pushed = vec3(0.0);
        }
        axis = turn.xyz;
    }
    here.xyz += pushed;
    if (here.w < 0.02) {
        place = vec4(-1e5, -1e5, 1.0, 0.0), shape = colour = vec4(0.0);
        return;
    }
    vec4 along = texelFetch(shapes, at, 0), across = texelFetch(shapes, at + down, 0);
    vec4 own = texelFetch(shapes, at + 3 * down, 0);

    ivec3 bone = 3 * ivec3(joint.xyz);
    vec4 row[3];
    for (int k = 0; k < 3; k++)
        row[k] = carried.x * frame.bones[bone.x + k] + carried.y * frame.bones[bone.y + k]
               + carried.z * frame.bones[bone.z + k];
    vec4 point = vec4(here.xyz, 1.0);
    vec3 to = vec3(dot(row[0], point), dot(row[1], point), dot(row[2], point)) - frame.eye.xyz;
    vec3 cam = vec3(dot(frame.right.xyz, to), dot(frame.up.xyz, to), -dot(frame.back.xyz, to));
    float per = frame.back.w / cam.z;  // pixels for each unit
    cam.xy /= cam.z;

    // The three sides of the tuft, in the picture and away from it: together they are its outline.
    vec3 sides[3];
    sides[0] = turned(axis, along.xyz), sides[1] = turned(axis, across.xyz);
    sides[2] = normalize(cross(sides[0], sides[1])) * along.w;
    float wide = frame.seen.w, high = frame.seen.w, both = 0.0;
    vec2 deeper = vec2(0.0);
    for (int k = 0; k < 3; k++) {
        vec3 s = vec3(dot(row[0].xyz, sides[k]), dot(row[1].xyz, sides[k]), dot(row[2].xyz, sides[k]));
        float away = -dot(frame.back.xyz, s);
        vec2 seen = per * vec2(dot(frame.right.xyz, s) - cam.x * away, cam.y * away - dot(frame.up.xyz, s));
        wide += seen.x * seen.x, high += seen.y * seen.y, both += seen.x * seen.y;
        deeper += seen * away;
    }
    float mean = 0.5 * (wide + high), apart = 0.5 * (wide - high), far = sqrt(apart * apart + both * both);
    float longest = mean + far, shortest = max(mean - far, 0.5 * frame.seen.w);
    // Of the two ways to tell where the long side points, the one that never divides by nothing.
    vec2 way = apart > 0.0 ? vec2(apart + far, both) : vec2(both, far - apart);
    way = far > 1e-6 ? normalize(way) : vec2(1.0, 0.0);
    vec2 aside = vec2(-way.y, way.x);
    place = vec4(frame.middle.xy + frame.back.w * vec2(cam.x, -cam.y), cam.z, ENDS * dot(way, deeper) / sqrt(longest));
    shape = vec4(ENDS * sqrt(longest) * way, ENDS * sqrt(shortest), ENDS * dot(aside, deeper) / sqrt(shortest));

    // Its colour, from here and in this light. Both directions are told as the tuft has them, wherever it turned to.
    vec3 seen = frame.seen.x * row[0].xyz + frame.seen.y * row[1].xyz + frame.seen.z * row[2].xyz;
    vec3 lamp = frame.lamp.x * row[0].xyz + frame.lamp.y * row[1].xyz + frame.lamp.z * row[2].xyz;
    seen = turned(-axis, normalize(seen)), lamp = turned(-axis, normalize(lamp));
    float light = 1.0;
    for (int k = 0; k < 6; k++) {
        vec4 change = signed(texelFetch(tones, at + (1 + k) * down, 0));
        own.rgb += (k < 3 ? seen[k] : lamp[k - 3]) * frame.middle.z * change.rgb;
        light += frame.middle.w * change.a * (k < 4 ? frame.pose[0][k] : frame.pose[1][k - 4]);
    }
    vec4 more[3];
    for (int k = 0; k < 3; k++) more[k] = signed(texelFetch(tones, at + (7 + k) * down, 0));
    light += frame.middle.w * (dot(vec2(more[0].xy), frame.pose[1].zw) + dot(vec2(more[0].zw), frame.pose[2].xy)
           + dot(vec2(more[1].xy), frame.pose[2].zw) + dot(vec2(more[1].zw), frame.pose[3].xy)
           + more[2].x * frame.pose[3].z);
    own.rgb *= 1.0 - frame.dark.x * (1.0 - smoothstep(0.0, LOW, to.y + frame.eye.y)) * TAKEN;
    colour = vec4(clamp(own.rgb * clamp(light, 0.1, 2.5), 0.0, 1.0), own.a * here.w);
}
