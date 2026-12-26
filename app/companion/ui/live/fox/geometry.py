"""Vectors and rotations as plain tuples. A few bones do not need numpy, which nobody loads before a fox is shown."""

from __future__ import annotations

import math
from typing import Final

Vec = tuple[float, float, float]
Mat = tuple[Vec, Vec, Vec]

STILL: Final[Mat] = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def smooth(t: float) -> float:
    """From 0 to 1, slowly at both ends."""
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def add(a: Vec, b: Vec) -> Vec:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def mul(a: Vec, k: float) -> Vec:
    return (a[0] * k, a[1] * k, a[2] * k)


def mix(a: Vec, b: Vec, k: float) -> Vec:
    return (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k, a[2] + (b[2] - a[2]) * k)


def dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a: Vec, b: Vec) -> Vec:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def length(a: Vec) -> float:
    return math.sqrt(dot(a, a))


def unit(a: Vec) -> Vec:
    return mul(a, 1.0 / (length(a) or 1e-9))


def turn(matrix: Mat, v: Vec) -> Vec:
    return (dot(matrix[0], v), dot(matrix[1], v), dot(matrix[2], v))


def times(a: Mat, b: Mat) -> Mat:
    (a0, a1, a2), (b0, b1, b2) = a, b
    return (
        (
            a0[0] * b0[0] + a0[1] * b1[0] + a0[2] * b2[0],
            a0[0] * b0[1] + a0[1] * b1[1] + a0[2] * b2[1],
            a0[0] * b0[2] + a0[1] * b1[2] + a0[2] * b2[2],
        ),
        (
            a1[0] * b0[0] + a1[1] * b1[0] + a1[2] * b2[0],
            a1[0] * b0[1] + a1[1] * b1[1] + a1[2] * b2[1],
            a1[0] * b0[2] + a1[1] * b1[2] + a1[2] * b2[2],
        ),
        (
            a2[0] * b0[0] + a2[1] * b1[0] + a2[2] * b2[0],
            a2[0] * b0[1] + a2[1] * b1[1] + a2[2] * b2[1],
            a2[0] * b0[2] + a2[1] * b1[2] + a2[2] * b2[2],
        ),
    )


def transposed(m: Mat) -> Mat:
    """Of a rotation this is the way back."""
    (a, b, c), (d, e, f), (g, h, i) = m
    return ((a, d, g), (b, e, h), (c, f, i))


def partly(m: Mat, much: float) -> Mat:
    """The same rotation, but only so much of its angle."""
    axis = (m[2][1] - m[1][2], m[0][2] - m[2][0], m[1][0] - m[0][1])
    long = length(axis)
    if long < 1e-6:
        return STILL
    x, y, z = mul(axis, 1.0 / long)
    angle = much * math.acos(max(-1.0, min(1.0, (m[0][0] + m[1][1] + m[2][2] - 1.0) / 2.0)))
    c, s = math.cos(angle), math.sin(angle)
    k = 1.0 - c
    return (
        (c + x * x * k, x * y * k - z * s, x * z * k + y * s),
        (y * x * k + z * s, c + y * y * k, y * z * k - x * s),
        (z * x * k - y * s, z * y * k + x * s, c + z * z * k),
    )


def stretched(m: Mat, s: Vec) -> Mat:
    """`m` after a stretch along its own axes."""
    a, b, c = m
    return (
        (a[0] * s[0], a[1] * s[1], a[2] * s[2]),
        (b[0] * s[0], b[1] * s[1], b[2] * s[2]),
        (c[0] * s[0], c[1] * s[1], c[2] * s[2]),
    )


def rotation(pitch: float, yaw: float, roll: float) -> Mat:
    """Nod (x), turn (y) and tilt (z), in radians."""
    cx, sx = math.cos(pitch), math.sin(pitch)
    cy, sy = math.cos(yaw), math.sin(yaw)
    cz, sz = math.cos(roll), math.sin(roll)
    return (
        (cy * cz + sy * sx * sz, -cy * sz + sy * sx * cz, sy * cx),
        (cx * sz, cx * cz, -sx),
        (-sy * cz + cy * sx * sz, sy * sz + cy * sx * cz, cy * cx),
    )


def swing(a: Vec, b: Vec) -> Mat:
    """The shortest rotation from direction `a` to direction `b` (both of length 1)."""
    x, y, z = cross(a, b)
    c = max(-0.98, dot(a, b))
    k = 1.0 / (1.0 + c)
    return (
        (1 - k * (y * y + z * z), k * x * y - z, k * x * z + y),
        (k * x * y + z, 1 - k * (x * x + z * z), k * y * z - x),
        (k * x * z - y, k * y * z + x, 1 - k * (x * x + y * y)),
    )
