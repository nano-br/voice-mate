#version 440
#extension GL_GOOGLE_include_directive : require
// The piece of the floor where the shadow of the fox lies.
#include "fur.glsl"

layout(location = 0) out vec2 at;

void main() {
    at = vec2(gl_VertexIndex & 1, gl_VertexIndex >> 1);
    vec4 point = vec4(mix(frame.ground.x, frame.ground.z, at.x), 0.0, mix(frame.ground.y, frame.ground.w, at.y), 1.0);
    int bone = int(frame.dark.y + 0.5);
    vec3 to = vec3(dot(frame.bones[bone], point), dot(frame.bones[bone + 1], point), dot(frame.bones[bone + 2], point))
            - frame.eye.xyz;
    vec3 cam = vec3(dot(frame.right.xyz, to), dot(frame.up.xyz, to), -dot(frame.back.xyz, to));
    vec2 pixel = frame.middle.xy + frame.back.w * vec2(cam.x, -cam.y) / cam.z;
    gl_Position = onScreen(pixel, cam.z) * cam.z;  // so that the picture lies on the floor, and does not stand
}
