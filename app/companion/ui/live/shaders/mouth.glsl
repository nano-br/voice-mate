// An open mouth, as it was painted in a square of its own. Needs fur.glsl.

layout(binding = 3) uniform sampler2D inside;

vec4 mouthAt(vec2 pixel) {  // counted from the upper left corner of the picture
    float side = frame.face[3].w;
    vec2 at = floor(pixel - frame.face[3].yz);
    if (side < 1.0 || at.x < 0.0 || at.y < 0.0 || at.x >= side || at.y >= side) return vec4(0.0);
    return texelFetch(inside, ivec2(at.x, frame.clip.w > 0.0 ? at.y : float(textureSize(inside, 0).y) - 1.0 - at.y), 0);
}
