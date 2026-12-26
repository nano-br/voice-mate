// The numbers of an open mouth (jaws.py), in the same order. Needs fur.glsl.

layout(std140, binding = 1) uniform Mouth {
    vec4 box;         // the square it is painted in: its upper left corner in the picture and its side, in pixels, or no
                      // side for the whole picture; and how much farther away than they are its parts say they are
    vec4 jaw;         // its hinge: how high, and how far ahead; how far it turned, in radians; and how much lower the
                      // teeth in it stand, behind the lip
    vec4 head[3];     // from a head that looks ahead to the room, row by row
    vec4 window[17];  // from one corner of the lips to the other: how high the edge of the upper one is, and of the lower
} mouth;
