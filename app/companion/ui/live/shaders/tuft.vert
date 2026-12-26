#version 440
#extension GL_GOOGLE_include_directive : require
// The three corners of a tuft, from what settle.frag found out about it. A square around its outline is less to paint,
// but twice as many triangles, and those are what a processor that draws takes its time for.
#include "fur.glsl"
#include "eyes.glsl"

layout(location = 0) in uint number;  // of the tuft, for each corner: they come from the farthest to the nearest
layout(location = 0) out vec2 corner;
layout(location = 1) flat out vec4 tint;
layout(location = 2) flat out int dips;  // into which ball of the eyes it may go; -1 for nearly all of them

layout(binding = 2) uniform sampler2D places;
layout(binding = 3) uniform sampler2D shapes;
layout(binding = 4) uniform sampler2D colours;

void main() {
    ivec2 at = ivec2(int(number) & 1023, int(number) >> 10);
    vec4 place = texelFetch(places, at, 0), shape = texelFetch(shapes, at, 0), colour = texelFetch(colours, at, 0);
    int which = gl_VertexIndex % 3;  // of the smallest triangle around a circle: one tip where the tuft ends
    corner = which == 0 ? vec2(2.0, 0.0) : vec2(-1.0, which == 1 ? -1.7320508 : 1.7320508);
    vec2 aside = shape.z * vec2(-shape.y, shape.x) / max(length(shape.xy), 1e-6);
    tint = vec4(colour.rgb * colour.a, colour.a);
    gl_Position = onScreen(place.xy + corner.x * shape.xy + corner.y * aside,
                           place.z + corner.x * place.w + corner.y * shape.w);
    dips = -1;
    for (int i = 0; i < 2; i++) {
        vec4 ball = both.eyes[i].at;
        float radius = both.eyes[i].above.w;  // in pixels; and as deep as it is wide
        if (distance(place.xy, ball.xy) < radius + length(shape.xy) + shape.z
            && abs(place.z - ball.w) < 1.5 * radius * ball.w / frame.back.w) dips = i;
    }
}
