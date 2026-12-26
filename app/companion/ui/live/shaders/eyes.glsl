// The numbers of the eyes (lids.py), in the same order; and where the ray of a pixel meets one of them.

struct Eye {
    vec4 ball[3];   // from the ray of a pixel to one through a ball of radius 1, row by row, and where that one starts
    vec4 ahead;     // where it looks; the size of the pupil
    vec4 across;    // to its side; 1 for the left one, -1 for the right one
    vec4 above;     // and above; its radius in pixels
    vec4 window;    // where the light comes from, as it sees that: to its side and above, 1 long
    vec4 lids[3];   // from a place on the ball to where the lids see it: to the corner, up and ahead, row by row; and
                    // the place where the light is seen on it
    vec4 at;        // its middle in the picture, half the size of what is drawn, how far away it is
    vec4 upper[8];  // how high the edge of the upper lid is, from one corner to the other, in radians
    vec4 lower[8];
};

layout(std140, binding = 1) uniform Eyes {
    Eye eyes[2];  // the farther one first
} both;

// How fast the fur that goes into a ball fades there, for each unit of depth: cut at once, its edge would be a saw.
const float DIP = 70.0;

// Where the ray through a point of the picture goes into the ball, and which way. False if it misses.
bool meets(Eye eye, vec2 pixel, out vec3 place, out vec3 ray, out float far) {
    vec3 to = vec3((pixel.x - frame.middle.x) / frame.back.w, (frame.middle.y - pixel.y) / frame.back.w, -1.0);
    vec3 from = vec3(eye.ball[0].w, eye.ball[1].w, eye.ball[2].w);
    ray = vec3(dot(eye.ball[0].xyz, to), dot(eye.ball[1].xyz, to), dot(eye.ball[2].xyz, to));
    float q = dot(ray, ray), b = dot(ray, from), left = b * b - q * (dot(from, from) - 1.0);
    if (left <= 0.0) return false;
    far = (-b - sqrt(left)) / q;
    place = normalize(from + far * ray);
    ray = normalize(ray);
    return true;
}
