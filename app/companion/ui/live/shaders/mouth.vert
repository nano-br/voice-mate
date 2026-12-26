#version 440
#extension GL_GOOGLE_include_directive : require
// The square an open mouth was painted in, in its place.
#include "fur.glsl"

void main() {
    vec2 at = frame.face[3].yz + frame.face[3].w * vec2(gl_VertexIndex & 1, gl_VertexIndex >> 1);
    gl_Position = onScreen(at, 0.5 * (NEAR + FAR));
}
