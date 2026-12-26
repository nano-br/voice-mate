#version 440
#extension GL_GOOGLE_include_directive : require
// A square around each eye.
#include "fur.glsl"
#include "eyes.glsl"

layout(location = 0) out vec2 pixel;
layout(location = 1) flat out int which;

void main() {
    which = gl_InstanceIndex;
    vec4 at = both.eyes[which].at;
    pixel = at.xy + at.z * (2.0 * vec2(gl_VertexIndex & 1, gl_VertexIndex >> 1) - 1.0);
    gl_Position = onScreen(pixel, at.w);
}
