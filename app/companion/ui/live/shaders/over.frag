#version 440
#extension GL_GOOGLE_include_directive : require
// The fur, over whatever lies behind the fox.
#include "fur.glsl"
#include "coat.glsl"

layout(location = 0) out vec4 colour;

void main() {
    ivec2 at = ivec2(gl_FragCoord.xy);
    colour = texelFetch(fur, at, 0);
    if (colour.a < 0.004) return;
    colour.rgb = frame.face[3].x * colour.a * furred(colour);
}
