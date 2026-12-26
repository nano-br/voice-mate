#version 440
#extension GL_GOOGLE_include_directive : require
// How far away the ball of an eye is: the fur behind it does not show, once it has faded (tuft.frag). Its colour comes
// later (eye.frag).
#include "fur.glsl"
#include "eyes.glsl"

layout(location = 0) in vec2 pixel;
layout(location = 1) flat in int which;
layout(location = 0) out vec4 colour;

void main() {
    vec3 place, ray;
    float far;
    if (!meets(both.eyes[which], pixel, place, ray, far)) discard;
    colour = vec4(0.0);
    gl_FragDepth = (far + 0.5 / DIP - NEAR) / (FAR - NEAR);
}
