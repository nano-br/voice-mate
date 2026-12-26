// What the shaders of the fur share: the numbers of the moment (fur.py), in the same order.

layout(std140, binding = 0) uniform Frame {
    vec4 right;     // the axes of whoever looks; and the size of the picture and the focal length, all in pixels
    vec4 up;
    vec4 back;
    vec4 eye;       // where that is; rows of tufts in a block of the tables
    vec4 seen;      // from the fox towards it; how soft the smallest tuft is, in square pixels
    vec4 lamp;      // towards the light; how much of what stands out of a face at rest stands out of this head
    vec4 middle;    // of the lens in the picture, from its upper left corner; what a whole byte of `tones` stands for:
                    // as a change of colour, and as a change of light
    vec4 clip;      // what this graphics interface wants: which way is up, and the depth, times and plus; and 1 where
                    // the pixels are counted from the top, -1 from the bottom
    vec4 pose[4];   // what it does to the light on the body: how near each arm is to ten places, where the head looks
    vec4 face[4];   // the small expressions; the light on everything; and the square an open mouth is painted in: its
                    // upper left corner and its side, in pixels, or no side
    vec4 tilt[3];   // the head of the photographs, from one that looks ahead, row by row; and first, how far the jaw
                    // turned, in radians, and how many pixels lie side by side in one of a small copy of the picture
    vec4 bones[57];
    vec4 joints[16];  // the three bones that carry each run of tufts; and which part it is of what bends, from 1 on
    vec4 rim;       // the colour of a light behind the fox; how far into the fur it comes, in pixels
    vec4 ground;    // where its shadow lies: left and back, right and front
    vec4 dark;      // how dark that is; the first row of the bone that carries it
} frame;

const float NEAR = 0.5, FAR = 30.0;

// The film the fox was photographed on: it gives an orange no blue until that is quite light, and then a lot, and never
// a red without any green, however dark. A tuft cannot learn it, for its colour is a plain sum, so the finished point
// gets it. What is white, cream, brown, black or pink is no orange, and stays.
vec3 developed(vec3 c) {
    c.g = max(c.g, c.r * (0.055 + 0.37 * c.r));
    float red = max(c.r, 1e-3), orange = 1.0 - smoothstep(0.88, 0.97, c.g / red);
    orange *= smoothstep(0.25, 0.40, (c.r - c.b) / red);
    c.g -= orange * smoothstep(0.80, 0.92, c.r) * max(0.0, c.g - 0.78 * c.r);
    float more = max(0.0, 1.589 * c.g - 0.123 * c.r - 0.453) - c.b;
    float less = smoothstep(0.42, 0.52, c.r) * (1.0 - smoothstep(0.26, 0.40, c.b / red));
    c.b += orange * more * (more > 0.0 ? smoothstep(0.50, 0.62, c.r) : less);
    return c;
}

// And the dye of its coat, a red fox and no golden one: only the hue turns, and all its light, its shade and its pale hairs
// stay as they were. White, black and what is pink keep their colour.
vec3 dyed(vec3 c) {
    float red = max(c.r, 1e-3), green = c.g / red, blue = c.b / red;
    float pink = smoothstep(0.72, 0.92, c.b / max(c.g, 1e-3)) * (1.0 - smoothstep(0.74, 0.88, green));
    float black = smoothstep(0.58, 0.70, green) * smoothstep(0.40, 0.56, blue) * (1.0 - smoothstep(0.35, 0.55, c.r));
    float white = smoothstep(0.70, 0.86, green) * smoothstep(0.62, 0.80, blue);
    float dye = (1.0 - pink) * (1.0 - black) * (1.0 - white);
    // How yellow it is, between red (0) and yellow (1), and how yellow it was meant to be.
    float hue = clamp((c.g - c.b) / max(c.r - c.b, 1e-3), 0.0, 1.0), pale = smoothstep(0.30, 0.75, blue);
    float turned = hue * mix(0.72, 0.82, pale);
    turned = mix(min(turned, 0.29), turned, smoothstep(0.16, 0.42, blue));  // nowhere is a red fox of the colour of mustard
    float b = c.b * mix(0.88, 1.0, pale), g = b + (c.r - b) * turned;
    float brown = 1.0 - smoothstep(0.22, 0.55, c.r);
    g = mix(g, min(g, c.r * 0.40), brown);
    // White is warm in the light, and warmer in the shade: never bluish.
    float snow = smoothstep(0.45, 0.65, c.r) * smoothstep(0.72, 0.84, green) * (1.0 - pink), day = smoothstep(0.50, 0.86, c.r);
    vec3 warm = dot(c, vec3(0.38, 0.47, 0.15)) * mix(vec3(1.115, 0.965, 0.850), vec3(1.050, 0.985, 0.925), day);
    return mix(mix(c, vec3(c.r, g, b), dye), warm, 0.8 * snow);
}

// Where a point of the picture is for the graphics card. Both it and the depth change evenly over the picture.
vec4 onScreen(vec2 pixel, float far) {
    vec2 at = 2.0 * pixel / vec2(frame.right.w, frame.up.w) - 1.0;
    float deep = 2.0 * (far - NEAR) / (FAR - NEAR) - 1.0;
    return vec4(at.x, -at.y * frame.clip.x, deep * frame.clip.y + frame.clip.z, 1.0);
}
