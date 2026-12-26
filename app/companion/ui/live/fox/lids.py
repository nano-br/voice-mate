"""The eyes of the fox: two balls that turn with the head, and the lids that slide over them.

The lids were put in place beforehand like everything else that bends (tufts.py), but how they lie on the ball depends
on the whole face: a cheek that rises takes the lower one up with it, and the corners hang when it pleads or smiles.
The graphics card puts every tuft of them there (`slide` in settle.frag). What the shader of the eye paints (eye.frag)
has to end where they really are, so the tufts along their edges are followed here too, and the line they make goes
along with the numbers of the balls. All of them are followed only to find out which is nearer.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Final

import numpy as np

from app.companion.ui.live.fox.acting import Face
from app.companion.ui.live.fox.geometry import Vec, cross, dot, smooth, unit
from app.companion.ui.live.fox.skeleton import BONES
from app.companion.ui.live.fox.tufts import Bending, Data, Floats, View, between, rising

LIDS: Final = ("lidL", "lidR")
_POINTS: Final = 32  # of the edge of a lid, from one end of the ball to the other, as the shaders have them
_PLACES: Final = np.linspace(-1.0, 1.0, _POINTS)
_ROWS: Final = 13 + 2 * _POINTS // 4  # four numbers each, for every eye (eyes.glsl)
LID_ROWS: Final = 6 + _POINTS // 4  # and for what its lids do (settle.frag)
_MEETS: Final = 0.030  # radians: both eyes look at something near
_FOLLOW: Final = 0.70  # how much of a turn of the head the lights on the eyes do not take part in
# Where the light comes from that the eyes reflect, as the camera sees it.
_WINDOW_WAY: Final = np.array(unit((-0.62, 0.47, 0.60)), np.float32)
_HEAD: Final = BONES.index("head")


@dataclass(frozen=True, slots=True)
class Edges:
    """Of the lids of an eye: for places from one corner to the other, how high the edge is there, in radians."""

    upper: tuple[Floats, Floats]
    lower: tuple[Floats, Floats]


@dataclass(frozen=True, slots=True)
class Closed:
    """What the lids of an eye do: how much there is of each of their forms, and where that takes their edges."""

    much: Floats
    edges: Edges
    numbers: Floats  # for the graphics card (`lids` in settle.frag)


class Lid:
    """The tufts around one eye, and the ball they slide over. It never changes."""

    def __init__(self, data: Data, name: str) -> None:
        self.bending = Bending(data, name)
        self.side = 1.0 if name == "lidL" else -1.0
        self._balls: Floats = data[f"{name}/ball"].astype(np.float32)  # its middle: it sinks while the lids close
        self._knots = [data[f"{name}/axis{k}"].astype(np.float32) for k in range(2)]
        self.round: Floats = data[f"{name}/round"].astype(np.float32)  # makes the ball out of one of radius 1
        self.hinge: Floats = data[f"{name}/hinge"].astype(np.float32)  # to the corner, up and ahead, on that one
        self._back: Floats = self.round @ self.hinge
        self._into: Floats = np.linalg.inv(self._back)
        push: Floats = data[f"{name}/push"].astype(np.float32)  # what each small expression does to a tuft
        self.stirs = push.any(axis=(1, 2))
        self._pushes = self._pushed(push)
        self._low = data[f"{name}/low"]  # the tufts of the lower lid
        self.own: Floats = np.zeros((len(push), 4), np.float32)  # from where a tuft hangs to its middle
        self.own[:, :3], self.own[self._low, 3] = data[f"{name}/own"], 1.0
        self._middles = self.bending.moved(self.own[:, :3])
        edge = data[f"{name}/edge"]
        self._edge, self._edge_pushes = self.bending.of(edge), self._pushed(push[edge])
        self._lines = data[f"{name}/upper"], data[f"{name}/lower"]

    def _pushed(self, push: Floats) -> Floats:
        """As the lids see it, one row for each expression."""
        result: Floats = (push @ self._into.T).swapaxes(0, 1).reshape(push.shape[1], -1)
        return result

    def ball(self, upper: float, lower: float) -> Floats:
        return between(self._balls, self._knots, (upper, lower))

    def close(self, upper: float, lower: float, small: Floats, hangs: float) -> Closed:
        """With its edges at these heights, `small` of each of the small expressions, and corners that hang."""
        much, ball = self.bending.much(upper, lower), self.ball(upper, lower)
        _, own = self._stirred(self.bending.places(much, self._edge) - ball, self._edge_pushes, small)
        above, below = (_line(own[line]) for line in self._lines)
        past = np.maximum(below[1] - np.interp(below[0], *above), 0.0)
        numbers = np.zeros((LID_ROWS, 4), np.float32)
        numbers[0:3, :3], numbers[0:3, 3] = self._into, ball
        numbers[3:6, :3], numbers[3, 3] = self._back, hangs
        numbers[6:] = np.interp(_PLACES, below[0], past).reshape(-1, 4)
        return Closed(much, Edges(above, (below[0], below[1] - past)), numbers)

    def places(self, closed: Closed, small: Floats) -> Floats:
        """Where the middle of every tuft is then, for whoever wants to know which is farther away."""
        ball, hangs, past = closed.numbers[0:3, 3], float(closed.numbers[3, 3]), closed.numbers[6:].ravel()
        was, own = self._stirred(self.bending.places(closed.much, self._middles) - ball, self._pushes, small)
        # The lower lid stops where it meets the upper one: the line of the lashes stays in sight, an arch.
        before, low = was[self._low], own[self._low]
        near = rising(1.30, 0.60, np.hypot(before[:, 0], before[:, 1]) * (before[:, 1] < 0))
        angle = np.interp(low[:, 0] / np.sqrt(np.einsum("ij,ij->i", low, low)), _PLACES, past) * near
        own[self._low, 1], own[self._low, 2] = _around(low[:, 1], low[:, 2], angle)
        # The lids lean around the ball, the more the nearer to their edges, and their far end stays in the face.
        own[:, 0], own[:, 1] = _around(
            own[:, 0], own[:, 1], -hangs * rising(1.50, 1.02, np.hypot(own[:, 0], own[:, 1]))
        )
        result: Floats = own @ self._back.T + ball
        return result

    def _stirred(self, places: Floats, pushes: Floats, small: Floats) -> tuple[Floats, Floats]:
        """Some tufts as the lids see them, from the middle of the ball: before the face pushes them, and after it."""
        was = places @ self._into.T
        own = was + (small @ pushes).reshape(-1, 3)
        # A cheek that rises takes the lower lid up with it, over the ball and not away from it.
        far = np.einsum("ij,ij->i", was, was) - own[:, 0] ** 2 - own[:, 1] ** 2
        hugs = np.minimum(np.sqrt(np.maximum(far, 0.0)), own[:, 2])
        own[:, 2] += (hugs - own[:, 2]) * rising(1.45, 0.95, np.hypot(was[:, 0], was[:, 1]))
        return was, own


class Eyes:
    """Both of them, with their lids."""

    def __init__(self, data: Data, tilt: Floats) -> None:
        self.lids = {name: Lid(data, name) for name in LIDS}
        sight: Floats = data["sight"].astype(np.float32)  # the head at rest, as the camera of the photographs sees it
        self._faces: Floats = tilt @ sight.T
        self._inwards = {name: sight @ np.linalg.inv(lid.round) for name, lid in self.lids.items()}
        self._sees = {name: lid.hinge.T @ sight.T for name, lid in self.lids.items()}
        self._sizes = {name: float(np.linalg.norm(lid.round, 2)) for name, lid in self.lids.items()}

    def way(self, name: str, face: Face) -> tuple[float, float, float]:
        """What says where the lids of this eye are: their edges, and how far their corners hang."""
        upper, lower = (face.upper_l, face.lower_l) if name == "lidL" else (face.upper_r, face.lower_r)
        # A plea drops the outer corners and a frown the inner ones. Halfway down they hang too, and also above the
        # raised cheeks of a smile: a lid that slopes to the nose is a sly look.
        half = smooth((upper + 0.36) / 0.31) * (1.0 - smooth((upper - 0.20) / 0.55))
        smiles = smooth((face.cheeks - 0.10) / 0.45)
        hangs = 0.24 * face.plead - 0.26 * face.frown + 0.30 * half + 0.28 * smiles
        return upper, lower, self.lids[name].side * hangs

    def close(self, name: str, face: Face, small: Floats) -> Closed:
        upper, lower, hangs = self.way(name, face)
        return self.lids[name].close(upper, lower, small, hangs)

    def numbers(self, face: Face, view: View, bones: Floats, lids: dict[str, Closed]) -> Floats:
        """What the shaders of the eyes have to know (eyes.glsl), the farther one first."""
        head = bones[_HEAD, :, :3] / np.sqrt(np.einsum("ij,ij->j", bones[_HEAD, :, :3], bones[_HEAD, :, :3]))
        # The lights stay where they are when the head turns; but if they did so altogether, they would leave the eyes.
        facing = view.axes @ head @ self._faces
        lights: Floats = _partly(facing, _FOLLOW).T @ facing
        x, y, z = (_WINDOW_WAY @ lights).tolist()
        window = (x, y, z)
        eyes = []
        for name, lid in self.lids.items():
            upper, lower, hangs = self.way(name, face)
            middle = bones[_HEAD, :, :3] @ lid.ball(upper, lower) + bones[_HEAD, :, 3]
            to = (view.axes @ (middle - view.eye)).tolist()
            far, wide = -to[2], 1.0 + 0.13 * face.swell
            spread = view.focal * self._sizes[name] * wide / max(far, 0.5)
            ahead, across, above = _axes(face.gaze_x - _MEETS * lid.side, face.gaze_y)
            aside, up = dot(window, across), dot(window, above)
            flat = max(math.hypot(aside, up), 1e-3)
            inwards = self._inwards[name] @ head.T / wide  # to one of radius 1 that the camera of the photographs sees
            c, s = math.cos(hangs), math.sin(hangs)
            numbers = np.empty((_ROWS, 4), np.float32)
            numbers[0:3, :3], numbers[0:3, 3] = inwards @ view.axes.T, inwards @ (view.eye - middle)
            numbers[3:6] = (*ahead, face.pupil), (*across, lid.side), (*above, spread)
            numbers[6:9, :3], numbers[6:9, 3] = lights, (aside / flat, up / flat, min(flat, 0.85))
            corner, high, forth = self._sees[name]
            numbers[9:12, :3], numbers[9:12, 3] = (c * corner - s * high, s * corner + c * high, forth), 0.0
            numbers[12] = (
                view.middle[0] + view.focal * to[0] / far,
                view.middle[1] - view.focal * to[1] / far,
                spread * 1.05 + 2.0,
                far,
            )
            lines = lids[name].edges
            numbers[13:21] = np.interp(_PLACES, *lines.upper).reshape(-1, 4)
            numbers[21:] = np.interp(_PLACES, *lines.lower).reshape(-1, 4)
            eyes.append((-far, numbers))
        eyes.sort(key=lambda eye: eye[0])
        return np.concatenate([numbers for _, numbers in eyes])


def _axes(aside: float, up: float) -> tuple[Vec, Vec, Vec]:
    """Where an eye looks, and what is to its side and above, as the camera of the photographs sees it."""
    ahead = (math.sin(aside) * math.cos(up), math.sin(up), math.cos(aside) * math.cos(up))
    across = unit(cross((0.0, 1.0, 0.0), ahead))
    return ahead, across, cross(ahead, across)


def _around(x: Floats, y: Floats, angle: Floats) -> tuple[Floats, Floats]:
    c, s = np.cos(angle), np.sin(angle)
    return x * c - y * s, x * s + y * c


def _line(edge: Floats) -> tuple[Floats, Floats]:
    """How high an edge is on the ball, from one corner to the other."""
    at = edge / np.linalg.norm(edge, axis=1)[:, None]
    at = at[np.argsort(at[:, 0])]
    return at[:, 0], np.arctan2(at[:, 1], at[:, 2])


def _partly(turn: Floats, much: float) -> Floats:
    """The same turn, but only so much of its angle."""
    (a, b, c), (d, e, f), (g, h, i) = turn.tolist()
    angle = math.acos(max(-1.0, min(1.0, (a + e + i - 1.0) / 2.0)))
    if angle < 1e-5:
        return np.eye(3, dtype=np.float32)
    x, y, z = ((h - f, c - g, d - b)[k] / (2.0 * math.sin(angle)) for k in range(3))
    s, v = math.sin(much * angle), 1.0 - math.cos(much * angle)
    return np.array(
        [
            [1.0 - v * (y * y + z * z), v * x * y - s * z, v * x * z + s * y],
            [v * x * y + s * z, 1.0 - v * (x * x + z * z), v * y * z - s * x],
            [v * x * z - s * y, v * y * z + s * x, 1.0 - v * (x * x + y * y)],
        ],
        np.float32,
    )
