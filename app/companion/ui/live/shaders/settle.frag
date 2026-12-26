#version 440
#extension GL_GOOGLE_include_directive : require
// How every tuft is bent, where that takes it in this picture, and in which light: one pixel for each of them. What
// comes out is read by tuft.vert, three times for each tuft.
#include "fur.glsl"
#include "face.glsl"

layout(std140, binding = 1) uniform Bends {  // what bends (fur.py), and the lids (lids.py): first the left one
    vec4 finds[8];   // of each part: where its forms would begin for the first tuft of all, how many texels there are
                     // for each tuft, the first of its numbers in `much`, and which lid it is, -1 for none
    vec4 much[32];   // how much there is of each form, one part after the other
    vec4 lids[76];   // each: three rows from the head to where the lids see it (to the corner, up and ahead), and the
                     // middle of the ball; three rows back, and nothing and where the edges of both are; and from one
                     // corner to the other, in radians, how far the lower one would go past the upper, how high the
                     // edge of the upper one is and that of the lower one, and how far the upper one slid down
} bends;

layout(binding = 2) uniform sampler2D places;  // the tables of fur.py
layout(binding = 3) uniform sampler2D shapes;
layout(binding = 4) uniform sampler2D tones;
layout(binding = 5) uniform sampler2D forms;

layout(location = 0) out vec4 place;   // pixels to the right and down, how far away, and how much farther where it ends
layout(location = 1) out vec4 shape;   // from its middle to its end in pixels, half its width, how much farther its side is
layout(location = 2) out vec4 colour;  // and how much it covers

const vec3 NECK = vec3(0.0, 1.02, -0.04);  // what the head of the photographs was turned around
const float ENDS = 2.0;  // spreads from the middle, where nothing of it is left (tuft.frag)
const float LOW = 0.16;  // under this height the floor, which the fox itself darkens, takes light from it too
const vec3 TAKEN = vec3(0.50, 0.64, 0.62);  // and that much: least of the red, or orange fur would turn green
const int LID = 38;  // rows of numbers for each of them
const float SEAT = 0.26, FOLD = 0.20, BELOW = 0.16, ROUND = 0.16;  // what the shape of a lid does to the light (lidded)
const float PUFF = 0.22;                                           // and how much lighter the ball under a shut one makes it
const vec3 SKIN = vec3(0.115, 0.084, 0.068), RED = vec3(0.66, 0.27, 0.035);  // the edge of a lid, and the fur behind it

vec3 turned(vec3 axis, vec3 v) {  // `axis`: the last three numbers of a turn whose first is not below 0
    float w = sqrt(max(0.0, 1.0 - dot(axis, axis)));
    return v + 2.0 * cross(axis, cross(axis, v) + w * v);
}

// The neck gives way to a jaw that goes down into it, or its fur would show in front of the chin. `at` is in the room.
vec3 yields(vec3 at) {
    mat3 head = mat3(frame.bones[9].xyz, frame.bones[10].xyz, frame.bones[11].xyz);  // from the room to the head, and
    mat3 ahead = mat3(frame.tilt[0].xyz, frame.tilt[1].xyz, frame.tilt[2].xyz);      // from there to one that looks ahead
    vec3 p = ahead * (head * (at - vec3(frame.bones[9].w, frame.bones[10].w, frame.bones[11].w)) - NECK) + NECK;
    float much = frame.tilt[0].w * max(p.z + 0.10, 0.0) * smoothstep(0.0, 0.16, p.z) * smoothstep(0.76, 0.96, p.y)
               * (1.0 - smoothstep(0.22, 0.32, abs(p.x)));
    return at + (much * vec3(0.0, -1.0, -0.8)) * ahead * head;
}

vec4 texel(int n) { return texelFetch(forms, ivec2(n & 1023, n >> 10), 0); }

vec2 around(vec2 v, float angle) {
    float c = cos(angle), s = sin(angle);
    return vec2(v.x * c - v.y * s, v.x * s + v.y * c);
}

// One of the lines of a lid, from one corner to the other: `x` goes from -1 to 1.
float lineOf(int row, float x) {
    float at = clamp(x * 15.5 + 15.5, 0.0, 30.999);
    int i = int(at);
    return mix(bends.lids[row + i / 4][i % 4], bends.lids[row + (i + 1) / 4][(i + 1) % 4], at - float(i));
}

// A lid slides over the ball of its eye. `pushed` is what the face does to this tuft, and `own` leads from where it
// hangs to its middle; the last number is 1 on the lower lid. lids.py does the same for the edges. Says where the lids
// see it hang.
vec3 slide(int first, vec3 pushed, vec4 own, inout vec3 place, inout vec4 turn) {
    vec4 a = bends.lids[first], b = bends.lids[first + 1], c = bends.lids[first + 2];
    vec3 ball = vec3(a.w, b.w, c.w), from = place - ball;
    vec3 was = vec3(dot(a.xyz, from), dot(b.xyz, from), dot(c.xyz, from));
    vec3 now = was + vec3(dot(a.xyz, pushed), dot(b.xyz, pushed), dot(c.xyz, pushed));
    // What the face pushes goes over the ball and not away from it.
    float hugs = min(sqrt(max(0.0, dot(was, was) - dot(now.xy, now.xy))), now.z);
    now.z = mix(hugs, now.z, smoothstep(0.95, 1.45, length(was.xy)));
    if (own.w > 0.5) {  // the lower one stops where it meets the upper one: the line of the lashes stays, an arch
        float past = lineOf(first + 6, now.x / length(now));
        now.yz = around(now.yz, past * (1.0 - smoothstep(0.60, 1.30, was.y < 0.0 ? length(was.xy) : 0.0)));
    } else {  // and the upper one slopes between its corners, which are fixed, the more the nearer to its edge
        float slope = lineOf(first + 30, now.x / length(now));
        now.yz = around(now.yz, slope * (1.0 - smoothstep(1.02, 1.50, length(now.xy))));
    }
    a = bends.lids[first + 3], b = bends.lids[first + 4], c = bends.lids[first + 5];
    place = ball + vec3(dot(a.xyz, now), dot(b.xyz, now), dot(c.xyz, now)) + turned(turn.xyz, own.xyz);
    return now;
}

// An open eye is no hole in the fur. Its lids are thick, and where they meet the ball they lie in their own shade. The
// upper one has a fold, with light on what is below it, and the lower one is a little round. Their bare edges are the
// dark skin of a fox, but thin, and red fur begins right behind them: they were photographed with a black line around
// them, and dark hairs there look as if it had not slept. When it is shut, nothing of all this is left. `hangs`: see
// slide; `own`: the colour of the tuft before any light, and `lit` with it.
vec3 lidded(int first, vec3 hangs, bool low, vec3 own, vec3 lit) {
    float x = hangs.x / length(hangs), aside = abs(x), height = atan(hangs.y, max(hangs.z, 0.02));
    float away = low ? lineOf(first + 22, x) - height : height - lineOf(first + 14, x);  // from its edge
    float open = smoothstep(0.0, 1.3, bends.lids[first + 4].w - bends.lids[first + 5].w);
    float shade = (low ? 0.5 : 1.0) * SEAT * exp(-max(away, 0.0) / 0.10);  // under an eye, more of it would look tired
    if (low) {
        float swells = (away - 0.24) / 0.14;
        shade -= ROUND * exp(-swells * swells) * (1.0 - smoothstep(0.45, 0.95, aside));
    } else {
        float fold = (away - 0.30) / 0.085, under = (away - 0.15) / 0.10;
        shade += (FOLD * exp(-fold * fold) - BELOW * exp(-under * under)) * (1.0 - smoothstep(0.55, 0.95, aside));
    }
    float much = open * (1.0 - smoothstep(1.05, 1.55, length(hangs.xy)));
    float bare = (away - 0.01) / 0.055, black = 1.0 - smoothstep(0.30, 0.56, max(own.r, max(own.g, own.b)));
    lit = mix(lit, RED, 0.92 * open * black) * pow(vec3(1.0 - much * shade), vec3(0.80, 1.05, 1.15));
    // A shut eye is one line, thick in the middle, that its short lashes make.
    float shut = 1.0 - smoothstep(0.02, 0.30, bends.lids[first + 4].w - bends.lids[first + 5].w);
    float lash = (away - (low ? 0.0 : 0.010)) / (0.022 + 0.022 * (1.0 - aside * aside));
    float puffs = (abs(away) - 0.52) / 0.42;
    lit *= 1.0 + (low ? 0.6 : 1.0) * PUFF * shut * exp(-puffs * puffs) * (1.0 - smoothstep(0.50, 0.95, aside))
                 * (1.0 - smoothstep(1.00, 1.35, length(hangs.xy)));
    float ink = 0.80 * shut * exp(-lash * lash) * (1.0 - smoothstep(0.82, 0.99, aside));
    lit = mix(lit * (1.0 - 0.5 * ink), SKIN, ink * ink);  // hairs that only reach it get darker, and not grey
    // Only what lies on the ball is skin: seen from the same angle there is fur farther out, on the brow and the cheek.
    return mix(lit, SKIN, 0.90 * open * exp(-bare * bare) * (1.0 - smoothstep(1.05, 1.16, length(hangs))));
}

// A byte that stands for something between -1 and 1: 128 is nothing.
vec4 signed(vec4 x) { return x * (255.0 / 127.0) - 128.0 / 127.0; }

void main() {
    ivec2 at = ivec2(gl_FragCoord.xy), down = ivec2(0, int(frame.eye.w));
    vec4 here = texelFetch(places, at, 0), old = texelFetch(shapes, at + 2 * down, 0);
    vec4 carried = texelFetch(tones, at, 0), joint = frame.joints[int(carried.w * 255.0 + 0.5)];
    vec3 pushed = old.w > 0.5 ? expression(old.xyz) : vec3(0.0), axis = vec3(0.0), hangs = vec3(0.0);
    int lid = -1;
    bool low = false;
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
            vec4 middle = texel(first + each - 1);
            lid = LID * int(find.w), low = middle.w > 0.5;
            hangs = slide(lid, pushed, middle, here.xyz, turn);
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
    vec3 plain = own.rgb;

    ivec3 bone = 3 * ivec3(joint.xyz);
    vec4 row[3];
    for (int k = 0; k < 3; k++)
        row[k] = carried.x * frame.bones[bone.x + k] + carried.y * frame.bones[bone.y + k]
               + carried.z * frame.bones[bone.z + k];
    vec4 point = vec4(here.xyz, 1.0);
    vec3 to = vec3(dot(row[0], point), dot(row[1], point), dot(row[2], point));
    // What hangs on the hips and the chest, and the roots of the arms that are hidden in it.
    bool trunk = bone.x == 3, arm = bone.x >= 24 && bone.x < 42;
    if ((trunk || arm) && frame.tilt[0].w > 0.0) to = mix(to, yields(to), trunk ? 1.0 : carried.x);
    to -= frame.eye.xyz;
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
    vec3 lit = own.rgb * clamp(light, 0.1, 2.5);
    if (lid >= 0) lit = lidded(lid, hangs, low, plain, lit);
    colour = vec4(clamp(lit, 0.0, 1.0), own.a * here.w);
}
