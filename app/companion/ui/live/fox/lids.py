"""The eyes of the fox: two balls that turn with the head, and the lids that slide over them.

The lids were put in place beforehand like everything else that bends (tufts.py), but how they lie on the ball depends
on the whole face: between its corners the edge of the upper one slopes when it pleads or frowns. The corners themselves
are fixed in the face, as in every animal. Lids that turned around the eye, however little, looked like loose rings.
The graphics card puts every tuft of them there (`slide` in settle.frag). What the shader of the eye paints (eye.frag)
has to end where they really are, so the tufts along their edges are followed here too, and the line they make goes
along with the numbers of the balls. All of them are followed only to find out which is nearer.

Who looks at an eye from the side sees less of it than who looks into it: the fur of both lids hides a good part. With
lids as open as from the front the ball would stand out of the head, so here they come nearer to each other.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Final

import numpy as np

from app.companion.ui.live.fox.acting import Face
from app.companion.ui.live.fox.geometry import Vec, cross, dot, smooth, unit
from app.companion.ui.live.fox.skeleton import BONES
from app.companion.ui.live.fox.tufts import Bending, Data, Floats, View, between, rising, straight

LIDS: Final = ("lidL", "lidR")
PLACES: Final = np.linspace(-1.0, 1.0, 32)  # of the edge of a lid, from one corner to the other, as the shaders have it
_LINE: Final = len(PLACES) // 4  # rows of four numbers
EYE_ROWS: Final = 11 + 2 * _LINE  # of them for every eye (eyes.glsl)
LID_ROWS: Final = 6 + 4 * _LINE  # and for what its lids do (settle.frag)
_MEETS: Final = 0.030  # radians: both eyes look at something near
# Where the light comes from, and in what part of the eye it is seen: as the camera has it, in front of the fox.
_WINDOW: Final = np.array(unit((-0.62, 0.47, 0.60)), np.float32)
_GLINT: Final = np.array(unit((-0.33, 0.33, 0.884)), np.float32)
_FOLLOW: Final = 0.92  # how much of a turn of the head both go along with: a light that stayed would leave the eye
_BELOW, _ABOVE = 0.21, 0.16  # radians: how far it keeps from the edge of the upper lid, and from the lower one
# How near the lids of an eye come to each other when it is seen from the side: so much of the way of each to where they
# meet, bit by bit while the angle between where it points and who looks at it goes from the one number to the other.
_NEARER: Final = (0.42, 0.41)
_ASIDE: Final = (0.12, 0.85)  # radians: both eyes point outwards, so in a profile the near one is seen from there
_SHUT: Final = -0.40  # radians: where both edges are then
_OPEN: Final = (Face().upper_l, Face().lower_l)  # and in a face at rest
_CORNER, _LEVEL = 0.90, -0.10  # where the lids meet: how far to both sides of the middle, and how high (radians)
_LEANS: Final = 0.24  # the outer corner is higher than the inner one: so much for each step to the side
_HEAD: Final = BONES.index("head")


@dataclass(frozen=True, slots=True)
class Closed:
    """What the lids of an eye do: how much there is of each of their forms, and where that takes them."""

    much: Floats
    numbers: Floats  # for the graphics card (`lids` in settle.frag): the last four are lines, a number for each place

    @property
    def past(self) -> Floats:
        """How far the lower one would go past the upper, in radians."""
        return self.numbers[6 : 6 + _LINE].ravel()

    @property
    def upper(self) -> Floats:
        """How high the edge of the upper one is, in radians."""
        return self.numbers[6 + _LINE : 6 + 2 * _LINE].ravel()

    @property
    def lower(self) -> Floats:
        return self.numbers[6 + 2 * _LINE : 6 + 3 * _LINE].ravel()

    @property
    def slid(self) -> Floats:
        """How far down that is from where its hinge alone would have it."""
        return self.numbers[6 + 3 * _LINE :].ravel()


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

    def close(self, upper: float, lower: float, small: Floats, slopes: float, level: float) -> Closed:
        """With its edges at these heights, `small` of each of the small expressions, and an upper one that slopes, or that is
        so much of the way to level."""
        much, ball = self.bending.much(upper, lower), self.ball(upper, lower)
        _, own = self._stirred(self.bending.places(much, self._edge) - ball, self._edge_pushes, small)
        above, below = (_line(own[line]) for line in self._lines)
        at, hinged = above
        least: Floats = np.interp(at, *below).astype(np.float32)
        high = _levelled(at * self.side, hinged - _slope(at, hinged, slopes), level * _LEANS, least)
        above = at, high
        past = np.maximum(below[1] - np.interp(below[0], *above), 0.0)
        numbers = np.empty((LID_ROWS, 4), np.float32)
        numbers[0:3, :3], numbers[0:3, 3] = self._into, ball
        numbers[3:6, :3], numbers[3:6, 3] = self._back, (0.0, upper, lower)
        lines = (below[0], past), above, (below[0], below[1] - past), (at, hinged - high)
        numbers[6:] = np.concatenate([np.interp(PLACES, *line) for line in lines]).reshape(-1, 4)
        return Closed(much, numbers)

    def places(self, closed: Closed, small: Floats) -> Floats:
        """Where the middle of every tuft is then, for whoever wants to know which is farther away."""
        ball = closed.numbers[0:3, 3]
        was, own = self._stirred(self.bending.places(closed.much, self._middles) - ball, self._pushes, small)
        # The lower lid stops where it meets the upper one: the line of the lashes stays in sight, an arch.
        before, low = was[self._low], own[self._low]
        near = rising(1.30, 0.60, np.hypot(before[:, 0], before[:, 1]) * (before[:, 1] < 0))
        angle = np.interp(low[:, 0] / np.sqrt(np.einsum("ij,ij->i", low, low)), PLACES, closed.past) * near
        # The upper one slopes, the more the nearer to its edge, and its far end stays in the face.
        x = own[:, 0] / np.sqrt(np.einsum("ij,ij->i", own, own))
        slope = np.interp(x, PLACES, closed.slid) * rising(1.50, 1.02, np.hypot(own[:, 0], own[:, 1]))
        slope[self._low] = angle
        own[:, 1], own[:, 2] = _around(own[:, 1], own[:, 2], slope)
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

    def narrowed(self, face: Face, view: View, bones: Floats) -> Face:
        """The same face, but the lids of an eye that is seen from the side are nearer to each other."""
        head, near = straight(bones[_HEAD, :, :3]), {}
        for name, lid in self.lids.items():
            upper, lower = self.way(name, face)
            middle = bones[_HEAD, :, :3] @ lid.ball(upper, lower) + bones[_HEAD, :, 3]
            to = self._inwards[name] @ head.T @ (view.eye - middle)
            points = float(to @ self._sees[name][2]) / float(np.linalg.norm(to))
            much = smooth((math.acos(max(-1.0, min(1.0, points))) - _ASIDE[0]) / (_ASIDE[1] - _ASIDE[0]))
            near[name] = [_nearer(at, i, much) for i, at in enumerate((upper, lower))]
        (upper_l, lower_l), (upper_r, lower_r) = near["lidL"], near["lidR"]
        return replace(face, upper_l=upper_l, lower_l=lower_l, upper_r=upper_r, lower_r=lower_r)

    def way(self, name: str, face: Face) -> tuple[float, float]:
        """Where the edges of the lids of this eye are."""
        upper, lower = (face.upper_l, face.lower_l) if name == "lidL" else (face.upper_r, face.lower_r)
        return upper, lower

    def close(self, name: str, face: Face, small: Floats) -> Closed:
        upper, lower = self.way(name, face)
        # A plea takes the outer half down and a frown the inner one. Halfway shut the edge is level: one that goes down to
        # the nose, as the corners do, is a sly look. Nothing that a word does to the face has a part in this.
        level = 1.0 - smooth((upper - 0.05) / 0.35)
        almond = (1.0 - level) * (
            1.0 - smooth((upper - 0.20) / 0.55)
        )  # that of a narrow one goes down to the outer corner
        slopes = 0.30 * face.plead - 0.32 * face.frown + 0.20 * almond
        return self.lids[name].close(upper, lower, small, self.lids[name].side * slopes, level)

    def numbers(self, face: Face, view: View, bones: Floats, lids: dict[str, Closed]) -> Floats:
        """What the shaders of the eyes have to know (eyes.glsl), the farther one first."""
        head = straight(bones[_HEAD, :, :3])
        facing: Floats = (view.axes @ head @ self._faces).astype(np.float32, copy=False)
        lights: Floats = _partly(facing, _FOLLOW).T @ facing
        x, y, z = (_WINDOW @ lights).tolist()
        window = (x, y, z)
        eyes = []
        for name, lid in self.lids.items():
            upper, lower = self.way(name, face)
            middle = bones[_HEAD, :, :3] @ lid.ball(upper, lower) + bones[_HEAD, :, 3]
            to = (view.axes @ (middle - view.eye)).tolist()
            far, wide = -to[2], 1.0 + 0.13 * face.swell
            spread = view.focal * self._sizes[name] * wide / max(far, 0.5)
            ahead, across, above = _axes(face.gaze_x - _MEETS * lid.side, face.gaze_y)
            aside, up = dot(window, across), dot(window, above)
            flat = max(math.hypot(aside, up), 1e-3)
            inwards = self._inwards[name] @ head.T / wide  # to one of radius 1 that the camera of the photographs sees
            sees = self._sees[name]
            numbers = np.empty((EYE_ROWS, 4), np.float32)
            numbers[0:3, :3], numbers[0:3, 3] = inwards @ view.axes.T, inwards @ (view.eye - middle)
            numbers[3:6] = (*ahead, face.pupil), (*across, lid.side), (*above, spread)
            numbers[6] = (aside / flat, up / flat, 0.0, 0.0)
            numbers[7:10, :3], numbers[7:10, 3] = (
                sees,
                sees.T @ _glint((sees @ lights.T @ _GLINT).astype(np.float32, copy=False), lids[name]),
            )
            numbers[10] = (
                view.middle[0] + view.focal * to[0] / far,
                view.middle[1] - view.focal * to[1] / far,
                spread * 1.05 + 2.0,
                far,
            )
            numbers[11:] = lids[name].numbers[6 + _LINE : 6 + 3 * _LINE]
            eyes.append((-far, numbers))
        eyes.sort(key=lambda eye: eye[0])
        return np.concatenate([numbers for _, numbers in eyes])


def _glint(at: Floats, lids: Closed) -> Floats:
    """Where the light is seen on an eye, as its lids have it. It slides down with the upper one instead of hiding behind
    it: an eye without a light in it is a dead one."""
    x, y, z = at.tolist()
    high = float(np.interp(x, PLACES, lids.upper)) - _BELOW
    middle = 0.5 * (high + float(np.interp(x, PLACES, lids.lower)) + _ABOVE)
    up, far = min(math.atan2(y, z), max(high, middle)), math.hypot(y, z)
    return np.array([x, far * math.sin(up), far * math.cos(up)], np.float32)


def _axes(aside: float, up: float) -> tuple[Vec, Vec, Vec]:
    """Where an eye looks, and what is to its side and above, as the camera of the photographs sees it."""
    ahead = (math.sin(aside) * math.cos(up), math.sin(up), math.cos(aside) * math.cos(up))
    across = unit(cross((0.0, 1.0, 0.0), ahead))
    return ahead, across, cross(ahead, across)


def _slope(x: Floats, high: Floats, much: float) -> Floats:
    """How far down that takes the edge of an upper lid, which is `high` there: one half goes down and the other up, by a
    part of how far they are over the corners. Those stay, and it stays an arch."""
    result: Floats = np.maximum(high - _LEVEL, 0.0) * much * np.clip(x / _CORNER, -1.0, 1.0)
    return result


def _levelled(x: Floats, high: Floats, leans: float, least: Floats) -> Floats:
    """How high the edge of an upper lid is that goes down as it goes out, `x` being that way, and ends on the lower one,
    whose edge is at `least`: the corners stay where they are."""
    wide = np.sqrt(np.maximum(1.0 - x * x, 1e-4))
    down = np.arcsin(np.clip(np.sin(high) - leans * np.maximum(x + _CORNER, 0.0) / wide, -1.0, 1.0))
    result: Floats = np.where(np.abs(x) < _CORNER, np.maximum(down, np.minimum(high, least)), high)
    return result


def _around(x: Floats, y: Floats, angle: Floats) -> tuple[Floats, Floats]:
    c, s = np.cos(angle), np.sin(angle)
    return x * c - y * s, x * s + y * c


def _line(edge: Floats) -> tuple[Floats, Floats]:
    """How high an edge is on the ball, from one corner to the other."""
    at = edge / np.linalg.norm(edge, axis=1)[:, None]
    at = at[np.argsort(at[:, 0])]
    return at[:, 0], np.arctan2(at[:, 1], at[:, 2])


def _nearer(at: float, which: int, much: float) -> float:
    """Where the upper (0) or the lower (1) edge is in an eye seen from the side.

    A lid that hangs already, because she is calm or smiles, does not come any nearer than an open one would be there:
    otherwise nothing but a dark line would be left of the eye.
    """
    far, wide, part = abs(at - _SHUT), abs(_OPEN[which] - _SHUT), _NEARER[which]
    way = min(part * far, max(0.0, far - (1.0 - part) * wide))
    return at + much * math.copysign(way, _SHUT - at)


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
