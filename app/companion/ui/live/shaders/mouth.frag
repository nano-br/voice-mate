#version 440
#extension GL_GOOGLE_include_directive : require
// What lies between the lips, before the fur goes over its edge.
#include "fur.glsl"
#include "mouth.glsl"

layout(location = 0) out vec4 colour;

void main() {
    colour = mouthAt(vec2(gl_FragCoord.x, frame.clip.w > 0.0 ? gl_FragCoord.y : frame.up.w - gl_FragCoord.y));
}
