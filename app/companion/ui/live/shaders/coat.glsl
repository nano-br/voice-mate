// The fur as it was painted (tuft.frag), before anything is put over it or under it. Needs fur.glsl.

layout(binding = 2) uniform sampler2D fur;
layout(binding = 3) uniform sampler2D glow;  // of a light behind it (glow.frag), in a small copy of the picture

const vec3 SKULL = vec3(0.0, 1.36, -0.08), HALF = vec3(0.66, 0.50, 0.50);  // the head as a ball, before it moves
const vec3 BEHIND = vec3(0.893, 0.383, -0.237);  // towards that light, that stands behind it and to the right of the picture
const float GRAZES = 0.20;  // and how far round the head it comes

// How near the outline is, where the fox ends upwards or sideways: a light behind it shines through its fur there.
float outline() { return texture(glow, gl_FragCoord.xy / (frame.tilt[1].w * vec2(textureSize(glow, 0)))).r; }

// The same light also grazes the side of the head that is turned to it, where the outline is far away. The head is a
// ball for it, as wide as the cheeks: hairs lie in all directions, and only together are they round.
float grazed(vec2 pixel) {
    mat3 back = mat3(frame.bones[9].xyz, frame.bones[10].xyz, frame.bones[11].xyz);  // to the head as it was built
    vec3 away = vec3(frame.bones[9].w, frame.bones[10].w, frame.bones[11].w);
    vec3 from = (back * (frame.eye.xyz - away) - SKULL) / HALF, ray = back * ((pixel.x - frame.middle.x) * frame.right.xyz
              + (frame.middle.y - pixel.y) * frame.up.xyz - frame.back.w * frame.back.xyz) / HALF;
    float q = dot(ray, ray), b = dot(ray, from), left = b * b - q * (dot(from, from) - 1.0);
    if (left <= 0.0) return 0.0;
    float deep = sqrt(left / q);  // half of the way through it
    vec3 way = normalize((from - (b / q + deep / sqrt(q)) * ray) / HALF);
    float faces = max(dot(way, back * BEHIND) - GRAZES, 0.0) / (1.0 - GRAZES);
    return faces * sqrt(faces) * smoothstep(0.0, 0.45, deep);
}

// Its colour at this point of the picture, with the light behind the fox on it. `hair` is what was painted there.
vec3 furred(vec4 hair) {
    const float FROM = 0.55;
    vec3 own = dyed(developed(hair.rgb / hair.a));
    if (dot(frame.rim.rgb, vec3(1.0)) > 0.0) {
        // Hair takes some of the colour of the light, whatever its own is. The brightest light keeps its colour and its
        // fur: it nears white, or a full orange, without ever reaching it.
        vec2 pixel = vec2(gl_FragCoord.x, frame.clip.w > 0.0 ? gl_FragCoord.y : frame.up.w - gl_FragCoord.y);
        vec3 lit = own * own + (2.1 * outline() + 1.35 * grazed(pixel)) * frame.rim.rgb * (own * own + 0.025);
        float most = max(lit.r, max(lit.g, lit.b));
        own = sqrt(most > FROM ? lit * (1.0 - (1.0 - FROM) * exp((FROM - most) / (1.0 - FROM))) / most : lit);
    }
    return min(own, 1.0);
}
