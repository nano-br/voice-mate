#version 440
#extension GL_GOOGLE_include_directive : require
// How much of a light that stands behind the fox comes out between its hairs, in a small copy of the picture: the more,
// the less of what lies around a point the fox covers. It comes from above, and never from under the floor.
#include "fur.glsl"

layout(binding = 2) uniform sampler2D covers;

layout(location = 0) out vec4 colour;

const int LOOKS = 24;

void main() {
    vec2 size = vec2(textureSize(covers, 0));
    float reach = 1.12 * frame.rim.w / frame.tilt[1].w, ends = 0.0, all = 0.0;
    for (int k = 0; k < LOOKS; k++) {
        float turn = 2.3999632 * float(k);  // evenly over a disc, as the seeds of a sunflower lie
        vec2 way = vec2(cos(turn), sin(turn));
        vec2 away = reach * sqrt((float(k) + 0.5) / float(LOOKS)) * vec2(way.x, -frame.clip.w * way.y);
        float much = max(0.0, way.y + 0.3);
        all += much;
        ends += much * (1.0 - texture(covers, (gl_FragCoord.xy + away) / size).r);
    }
    colour = vec4(ends / all);
}
