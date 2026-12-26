#version 440
#extension GL_GOOGLE_include_directive : require
// How much of the picture the fox covers, in a small copy of it: each of its points is the middle of many. The eyes are
// no holes in the fox, and neither is a mouth, although there is no fur on them.
#include "fur.glsl"
#include "eyes.glsl"
#include "mouth.glsl"

layout(binding = 2) uniform sampler2D fur;

layout(location = 0) out vec4 colour;

bool onEye(vec2 pixel) {
    return length(pixel - both.eyes[0].at.xy) < both.eyes[0].above.w
        || length(pixel - both.eyes[1].at.xy) < both.eyes[1].above.w;
}

void main() {
    float grain = frame.tilt[1].w, covers = 0.0;
    int looks = grain > 4.0 ? 4 : 2;  // on a side, and between two pixels a look sees both
    vec2 whole = vec2(frame.right.w, frame.up.w);
    for (int k = 0; k < looks * looks; k++) {
        vec2 at = grain * (gl_FragCoord.xy - 0.5 + (vec2(k % looks, k / looks) + 0.5) / float(looks));
        vec2 pixel = vec2(at.x, frame.clip.w > 0.0 ? at.y : whole.y - at.y);
        covers += onEye(pixel) ? 1.0 : max(texture(fur, at / whole).a, min(mouthAt(pixel).a * 255.0 / 8.0, 1.0));
    }
    colour = vec4(covers / float(looks * looks));
}
