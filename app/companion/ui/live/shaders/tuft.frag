#version 440
#extension GL_GOOGLE_include_directive : require
// A tuft: most of it in the middle, and softly nothing where it ends or goes into the ball of an eye.
#include "fur.glsl"
#include "eyes.glsl"

layout(location = 0) in vec2 corner;
layout(location = 1) flat in vec4 tint;
layout(location = 2) flat in int dips;
layout(location = 0) out vec4 colour;

void main() {
    float left = max(0.0, 1.0 - dot(corner, corner)), much = left * left;
    if (dips >= 0) {
        vec2 pixel = vec2(gl_FragCoord.x, frame.clip.w > 0.0 ? gl_FragCoord.y : frame.up.w - gl_FragCoord.y);
        vec3 place, ray;
        float far;
        if (meets(both.eyes[dips], pixel, place, ray, far))
            much *= clamp((far - NEAR - gl_FragCoord.z * (FAR - NEAR)) * DIP + 0.5, 0.0, 1.0);
    }
    colour = tint * much;
}
