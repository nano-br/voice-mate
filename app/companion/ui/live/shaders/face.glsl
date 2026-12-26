// What the small expressions do to the face: the same for its fur (settle.frag) and for its lips (jaws.vert). Needs
// fur.glsl.

const vec2 EYE = vec2(0.228, 1.318);  // the middle of the left one, on a face at rest

float bell(vec3 a, vec3 centre, vec3 size) {
    vec3 d = (a - centre) / size;
    return exp(-dot(d, d));
}

// How far the face moves a point of a head that looks ahead. What gathers somewhere also stands out there: a cheek under
// an eye that smiles.
vec3 stirred(vec3 p) {
    float smile = frame.face[0].x, sorry = frame.face[0].y, press = frame.face[0].z, cheeks = frame.face[0].w;
    float full = frame.face[1].x, drawn = frame.face[1].y, lift = frame.face[1].z;
    float plead = frame.face[2].y, frown = frame.face[2].z, swell = frame.face[2].w;
    float up = p.x > 0.0 ? frame.face[1].w : frame.face[2].x;  // the brow of this side
    vec3 a = vec3(abs(p.x), p.yz);
    float side = p.x < 0.0 ? -1.0 : 1.0;
    float corner = bell(a, vec3(0.175, 1.080, 0.56), vec3(0.075, 0.070, 0.16));
    float hangs = bell(a, vec3(0.185, 1.075, 0.54), vec3(0.110, 0.090, 0.20));  // and more of the lip when it is sorry
    float pad = bell(a, vec3(0.085, 1.075, 0.70), vec3(0.080, 0.050, 0.16));
    float chin = bell(a, vec3(0.0, 0.985, 0.64), vec3(0.13, 0.060, 0.20));
    float cheek = bell(a, vec3(0.28, 1.13, 0.36), vec3(0.14, 0.10, 0.24));
    float jowl = bell(a, vec3(0.300, 1.075, 0.38), vec3(0.150, 0.110, 0.28));
    float ruff = bell(a, vec3(0.610, 1.120, 0.17), vec3(0.200, 0.160, 0.36));  // the long fur that ends the face
    float snout = bell(a, vec3(0.0, 1.165, 0.72), vec3(0.150, 0.100, 0.26));
    float below = a.y < 1.495 ? 0.060 : 0.140;  // the brows, and the skin over them that gives way, or it would fold
    vec2 eye = a.xy - EYE;
    cheek *= smoothstep(0.112, 0.200, length(eye));  // it gathers under an eye, and leaves the lid to itself
    float off = smoothstep(0.120, 0.185, length(eye));  // but not the rim of the eye: only the lids move it
    float inner = off * bell(a, vec3(0.135, 1.495, 0.40), vec3(0.075, below, 0.25));
    float outer = off * bell(a, vec3(0.262, 1.495, 0.33), vec3(0.085, below, 0.25));
    // The corners of its mouth, seen from the front: more than the little smile it always has lifts them, mouth shut too.
    float grin = max(smile - 0.25, 0.0);
    float lip = bell(a, vec3(0.180, 1.082, 0.69), vec3(0.078, 0.066, 0.17));
    float falls = bell(a, vec3(0.190, 1.070, 0.70), vec3(0.050, 0.070, 0.17));  // and they fall when it is sorry
    vec3 d = corner * (smile * vec3(0.012, 0.032, -0.010) + press * vec3(0.006, 0.0, 0.0));
    d += lip * grin * vec3(0.010, 0.050, -0.012);
    d.y += (hangs * 0.036 + falls * 0.017) * sorry;
    d += press * (pad * vec3(0.004, -0.004, 0.010) + chin * vec3(0.0, 0.010, 0.006));
    d += pad * cheeks * vec3(0.012, 0.008, -0.008);
    d += cheek * (cheeks * vec3(0.012, 0.058, 0.046) + smile * vec3(0.0, 0.012, 0.010));
    d += jowl * (full * vec3(0.044, 0.006, 0.034) + drawn * vec3(-0.010, -0.060, -0.021));
    d += ruff * (cheeks * vec3(0.010, 0.040, 0.0) + full * vec3(0.040, 0.004, 0.0) + drawn * vec3(-0.012, -0.041, 0.0));
    d += drawn * chin * vec3(0.0, -0.021, -0.004);
    d.y += snout * 0.020 * lift;
    d.y += inner * (0.044 * up + 0.080 * plead - 0.050 * frown) + outer * (0.072 * up - 0.030 * plead + 0.012 * frown);
    d.x -= inner * (0.016 * plead + 0.024 * frown);
    // The eyes grow when something amazes it, and push the fur around them away.
    d.xy += swell * 0.13 * (1.0 - smoothstep(0.125, 0.245, length(eye))) * eye;
    return vec3(side * d.x, d.y, d.z * frame.lamp.w);
}

// The same, on the head as its fur was taught: a little to the side.
vec3 expression(vec3 p) {
    vec3 d = stirred(p);
    return vec3(dot(frame.tilt[0].xyz, d), dot(frame.tilt[1].xyz, d), dot(frame.tilt[2].xyz, d));
}
