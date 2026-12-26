#version 440
#extension GL_GOOGLE_include_directive : require
// How much of the light the fox takes from the floor.
#include "fur.glsl"

layout(location = 0) in vec2 at;
layout(binding = 2) uniform sampler2D shadow;
layout(location = 0) out vec4 colour;

void main() {
    colour = vec4(0.0, 0.0, 0.0, frame.dark.x * texture(shadow, at).r);
}
