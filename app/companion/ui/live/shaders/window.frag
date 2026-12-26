#version 440
#extension GL_GOOGLE_include_directive : require
#include "jaws.glsl"
// The window between the lips. It leaves no colour: what matters is where it was. Only its near side is one: the far side
// is behind the fur of the near one, and must not open a hole in it.

layout(location = 0) in vec3 lit;  // not needed, but Direct3D counts what comes in from the first one
layout(location = 1) in vec4 way;
layout(location = 2) in vec3 from;
layout(location = 3) in vec3 where;
layout(location = 4) in vec2 crown;  // how near it is to the upper lip, and 2 on the window itself
layout(location = 0) out vec4 colour;

const vec3 TIP = vec3(0.470, 0.552, 0.45);  // where the tip of the upper lip begins and ends, and how far down its fur is left alone

void main() {
    if (dot(way.xyz, from) <= 0.0) discard;
    // The fur of the tip of the upper lip hangs in front of the opening too: seen from the side it would end in a step.
    float tip = smoothstep(0.72, 0.94, abs(normalize(from).x)) * smoothstep(TIP.x, TIP.y, where.z);
    if (mouth.box.w > 0.0 && crown.y > 1.5 && crown.x > mix(1.1, TIP.z, tip)) discard;
    colour = vec4(0.0 * lit, 0.0);
}
