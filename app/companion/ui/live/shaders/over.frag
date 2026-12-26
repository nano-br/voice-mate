#version 440
#extension GL_GOOGLE_include_directive : require
// The fur, over whatever lies behind the fox.
#include "fur.glsl"
#include "eyes.glsl"

layout(binding = 2) uniform sampler2D fur;
layout(location = 0) out vec4 colour;

const float REACH = 0.055;  // how far into the fur a light behind it comes: the head is about 1 high
const vec2 AROUND[8] = vec2[](vec2(1.0, 0.0), vec2(0.707, 0.707), vec2(0.0, 1.0), vec2(-0.707, 0.707),
                              vec2(-1.0, 0.0), vec2(-0.707, -0.707), vec2(0.0, -1.0), vec2(0.707, -0.707));

bool onEye(vec2 pixel) {
    return length(pixel - both.eyes[0].at.xy) < both.eyes[0].above.w
        || length(pixel - both.eyes[1].at.xy) < both.eyes[1].above.w;
}

// How near the outline is, where the fox ends upwards or sideways: a light behind it comes from above, and never
// from under the floor. The eyes are no holes in it, although there is no fur on them.
float outline(ivec2 at) {
    float reach = REACH * frame.back.w / dot(frame.back.xyz, frame.eye.xyz), ends = 0.0, all = 0.0;
    ivec2 last = textureSize(fur, 0) - 1;
    float down = frame.clip.w;
    vec2 pixel = vec2(gl_FragCoord.x, down > 0.0 ? gl_FragCoord.y : frame.up.w - gl_FragCoord.y);
    for (int k = 0; k < 16; k++) {
        vec2 way = AROUND[k & 7];
        if (k > 7) way = 0.5 * vec2(0.924 * way.x - 0.383 * way.y, 0.383 * way.x + 0.924 * way.y);
        float much = max(0.0, way.y + 0.3);
        all += much;
        vec2 away = reach * vec2(way.x, -way.y);
        if (onEye(pixel + away)) continue;
        ends += much * (1.0 - texelFetch(fur, clamp(at + ivec2(away.x, down * away.y), ivec2(0), last), 0).a);
    }
    return ends / all;
}

void main() {
    ivec2 at = ivec2(gl_FragCoord.xy);
    colour = texelFetch(fur, at, 0);
    if (colour.a < 0.004) return;
    vec3 own = developed(colour.rgb / colour.a);
    if (dot(frame.rim.rgb, vec3(1.0)) > 0.0) {
        // Hair takes some of the colour of the light, whatever its own is.
        float edge = outline(at);
        own += edge * edge * 1.5 * frame.rim.rgb * (own + 0.14);
    }
    colour.rgb = frame.face[3].x * colour.a * min(own, 1.0);
}
