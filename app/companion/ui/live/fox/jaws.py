"""The inside of the mouth: teeth, gums, palate and tongue, as solid bodies and not as tufts.

They were laid out as in the skull of a fox: every tooth keeps its place along the row, its size and the space to the next
one, and the tongue fills what the rows leave it. Everything hard belongs to a bone: the upper part goes with the head, and
the lower one turns with the jaw, that never bends. What is soft is found out here for every picture: where the edges of the
lips are, the skin between them and the gums, and the tongue. Nothing of all this can show anywhere but between the lips:
the window there is painted first, and everything else only through it (brush.py).
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Final

import numpy as np
from numpy.typing import NDArray

from app.companion.ui.live.fox.acting import Face
from app.companion.ui.live.fox.geometry import smooth
from app.companion.ui.live.fox.tufts import Data, Floats, View, between

JAWS: Final = "mouth.npz"
THIN_JAWS: Final = "mouth-thin.npz"  # with fewer triangles, for when the processor has to paint them
CORNER: Final = 16  # numbers of every corner: place, jaw; normal, gloss; colour, shade; and where the face moves it
MOUTH_ROWS: Final = 22  # of four numbers each, in the block of its shaders (jaws.glsl)
_VERSION: Final = 2
_ACROSS: Final = 17  # places from one corner of the mouth to the other, where the light knows how open it is
_WIDEST: Final = 0.19  # how far apart those corners are, from the middle
_MIDDLE: Final = np.array((0.0, 1.0, 0.44, 1.0), np.float32)  # of all of it, in the head
_ROOM: Final = 0.50  # how large a square around that middle has to be, wherever the head looks
_NEAR: Final = 0.8  # and how much nearer than the fox the mouth comes when it looks at who sits there
_OVER: Final = 0.008  # the window goes on so far under the fur of both lips
_TOUCH: Final = 0.024  # and less far where they are nearer than this to one another
# From the upper lip to the lower one: at the sides a cheek is drawn in between them, so much of how far apart they are.
_WEB: Final = ((0.0, 0.0), (0.12, 0.24), (0.28, 0.42), (0.46, 0.46), (0.64, 0.34), (0.82, 0.14), (1.0, 0.0))
_FROM, _TO = 0.015, 0.085  # how far from the middle that begins, and where all of it is there
# How far apart the lips still are where they end, of what they would be: at the corner, and at every 48th of their edge.
_MEET: Final = (0.0, 0.42, 0.72, 0.92, 1.0)
_STIRS: Final = (1.0, 0.9, 0.7, 0.3, 0.0)  # how much the small expressions move the skin, from the edge to the gum
_LINED: Final = (  # and its colour, on the upper lip and on the lower one: black at the edge, pink where the gum begins
    ("33221e", "1c0f0e", "120808", "0c0505", "080303"),
    ("33221e", "3b2522", "7d4a4a", "c27b7a", "d68d8a"),
)
_LIT: Final = (0.514, 0.385)  # ahead of the first all the light is left, and behind the second none
_SHADED: Final = (0.0, 0.35, 0.8, 1.0, 1.0)  # how much that counts, from the edge to the gum
_GLOSS: Final = ((0.10, 0.02, 0.0, 0.0, 0.0), (0.20, 0.40, 0.55, 0.55, 0.55))
_WET: Final = 0.62  # the tongue
_COVERS: Final = 0.032  # the lower lip of a round mouth stands so much higher over the teeth behind it
_ROUND: Final = (0.25, 0.80)  # from how round on, and where it is all of that
_CHEEK: Final = 4  # rows of a cheek, from the end of the upper lip to that of the lower one
_THROAT: Final = 25  # places across the throat, and how far behind the teeth it goes
_DEEP: Final = 0.060
_LAPS: Final = 0.010  # so far behind its sides the cheeks go on: no light comes in between them
_NEARER: Final = 0.08  # the fur of the neck stands closer than that behind it (jaws.vert)
_FLESH: Final = ("140707", "060202")  # its colour, at its sides and at its back
# Looked at from so far aside, one begins to see through the mouth (jaws.frag); and what is farther than this behind its
# far side is not its own fur any more.
_THROUGH: Final = 0.55
_BEYOND: Final = 0.06
# From the side nobody can tell a round mouth from any other open one, and what makes it round only gets in the way: from
# so far aside on it begins to be an ordinary one, and there it is.
_ASIDE: Final = (0.50, 0.72)


@dataclass(frozen=True, slots=True)
class Mouth:
    """What the graphics card has to know about an open one."""

    corners: Floats  # of what is soft: lips, tongue, and last the window between the lips
    numbers: Floats  # the block of the shaders (jaws.glsl)
    beyond: float | None  # from the side: what is farther away than this shows through it


class Jaws:
    """It never changes, so all the foxes share it."""

    def __init__(self, data: Data) -> None:
        numbers = json.loads(str(data["numbers"]))
        if numbers["version"] != _VERSION:
            raise RuntimeError(f"the mouth is of version {numbers['version']}, not {_VERSION}")
        self._hinge: tuple[float, float, float] = tuple(numbers["hinge"])
        self.turn = float(numbers["turn"])  # of the jaw, when it is as open as it goes, in radians
        # All of it is told in a head that looks ahead; the bone counts from one a little turned, as its fur was taught.
        tilt, neck = np.array(numbers["tilt"], np.float32), np.array(numbers["neck"], np.float32)
        self._tilt: Floats = np.eye(4, dtype=np.float32)
        self._tilt[:3, :3], self._tilt[:3, 3] = tilt, neck - tilt @ neck
        self.solid = _corners(
            data["place"],
            np.c_[data["normal"] / 127.0, data["gloss"] / 255.0],
            data["tone"] / 255.0,
            np.c_[data["grain"], np.zeros(len(data["place"]))],
        )
        self._lips: Floats = data["lips"].astype(np.float32)  # for each opening and width: upper, lower; three lines
        self._lip_ways = data["opens"].astype(np.float32), data["wides"].astype(np.float32)
        self._base: Floats = data["base"].astype(np.float32)  # where the gums begin: the lower one in the jaw
        self._tongue: Floats = data["tongue"].astype(np.float32)
        self._tongue_ways = [data[f"tongue_{name}"].astype(np.float32) for name in ("opens", "wides", "tips")]
        many = self._base.shape[1]
        rows = len(_STIRS)
        long, around = self._tongue.shape[3:5]
        old: Floats = data["old"].astype(np.float32)  # where the lips were on the face the expressions were told for
        skin = np.empty((2, rows, many, CORNER), np.float32)
        skin[..., 3] = 0.0
        skin[..., 7] = np.array(_GLOSS, np.float32)[:, :, None]
        skin[..., 8:11] = np.array([[_colour(name) for name in lip] for lip in _LINED], np.float32)[:, :, None]
        skin[..., 11] = 1.0
        skin[..., 12:15] = old[:, None]
        skin[..., 15] = np.array(_STIRS, np.float32)[None, :, None]
        tongue = np.zeros((long, around, CORNER), np.float32)
        tongue[..., 3], tongue[..., 7], tongue[..., 8:12] = 1.0, _WET, data["tongue_tone"] / 255.0
        tongue[..., 12:15] = self._tongue[1, 1, 0]  # its grain stays with it, however it moves
        # Across it from one cheek to the other: along the palate, down its back and along the floor.
        throat = np.zeros((7, _THROAT, CORNER), np.float32)
        self._back: Floats = (np.sin(np.linspace(0.0, math.pi, _THROAT)).clip(0.0) ** 0.6).astype(np.float32)
        near, far = (np.array(_colour(name), np.float32) for name in _FLESH)
        throat[..., 8:11] = near + (far - near) * self._back[:, None]
        throat[..., 11] = 1.0
        throat[..., 15] = -_NEARER * self._back
        # At its corners the mouth ends in a point.
        along = 48.0 * np.linspace(0.0, 1.0, many)
        self._meet: Floats = np.interp(np.minimum(along, 48.0 - along), range(len(_MEET)), _MEET).astype(np.float32)[
            :, None
        ]
        window = np.zeros((len(_WEB) + 2, many, CORNER), np.float32)
        window[..., 12:15], window[..., 15] = old[[0, *(int(share > 0.5) for share, _ in _WEB), 1]], 1.0
        window[..., 8] = np.array([1.0, *(1.0 - share for share, _ in _WEB), 0.0], np.float32)[:, None]
        # Seen from inside, the opening between the lips is dark: nobody looks through the mouth at what is behind it.
        veil = window[1:-1].copy()
        veil[..., 7], window[..., 7] = -1.0, -2.0
        self._skin, self._blade, self._throat, self._window, self._veil = skin, tongue, throat, window, veil
        # Corners that move: the lips, the cheeks, the throat, the tongue, that veil and the window.
        self.soft = sum(part[..., 0].size for part in (skin, tongue, throat, veil, window)) + 2 * _CHEEK * rows
        # Three corners for each triangle: of what is solid; then of what is soft; and of the window.
        first, soft = 0, []
        for down, across, closed in (
            (rows, many, False),
            (rows, many, False),
            (_CHEEK, rows, False),
            (_CHEEK, rows, False),
            (7, _THROAT, False),
            (long, around, True),
            (len(_WEB), many, False),
        ):
            soft.append(first + _triangles(down, across, closed))
            first += down * across
        solid, moves, veil_of = data["index"].reshape(-1), np.concatenate(soft[:-1]).ravel(), soft[-1].ravel()
        window_of = first + _triangles(len(_WEB) + 2, many).ravel()
        self.index: NDArray[np.uint32] = np.concatenate([solid, moves, veil_of, window_of]).astype(np.uint32)
        self.parts = len(solid), len(moves), len(veil_of), len(window_of)

    def seen(self, face: Face, bone: Floats, view: View) -> Face:
        """This face with the mouth it has when it is looked at from there."""
        if face.wide >= 0.0 or face.open < 1e-3:
            return face
        much = smooth((self._aside(bone @ self._tilt, view) - _ASIDE[0]) / (_ASIDE[1] - _ASIDE[0]))
        return replace(face, wide=face.wide * (1.0 - much))

    @staticmethod
    def _aside(head: Floats, view: View) -> float:
        """0 when the head looks at who sits there, and 1 when one sees it from the side."""
        to = head @ _MIDDLE - view.eye
        return abs(float(to @ head[:, 0])) / float(np.linalg.norm(to) * np.linalg.norm(head[:, 0]))

    def take(self, face: Face, bone: Floats, view: View, side: int) -> Mouth | None:
        """The mouth of this face, on a head that `bone` put there, in a square with sides of so many pixels. None while
        it is shut."""
        if face.open < 1e-3:
            return None
        lips = between(self._lips, self._lip_ways, (face.open, face.wide))
        between_them = lips.mean(axis=0)
        lips = between_them + (lips - between_them) * self._meet
        angle = self.turn * face.open
        c, s = math.cos(angle), math.sin(angle)
        base = self._base.copy()
        t = min(1.0, max(0.0, (-face.wide - _ROUND[0]) / (_ROUND[1] - _ROUND[0])))
        sunk = _COVERS * t * t * (3.0 - 2.0 * t)
        base[1, :, 1] -= sunk
        up, ahead = base[1, :, 1] - self._hinge[1], base[1, :, 2] - self._hinge[2]
        base[1, :, 1], base[1, :, 2] = self._hinge[1] + up * c - ahead * s, self._hinge[2] + up * s + ahead * c
        skin, blade, window = self._skin.copy(), self._blade.copy(), self._window.copy()
        for k in range(2):
            edge, turned, inner = lips[k]
            # Between the skin that turns inwards and the gum there is a fold.
            fold = 0.5 * (inner + base[k]) + np.array((0.0, 0.004 if k == 0 else -0.004, 0.0), np.float32)
            under = base[k] + 0.12 * (base[k] - fold)  # it goes on a little under the gum: no gap between them
            skin[k, :, :, :3] = np.stack([edge, turned, inner, fold, under])
            skin[k, :, :, 4:7] = _normals(skin[k, :, :, :3], _INSIDE)
            # The farther back, the darker.
            left = np.clip((self._base[k, :, 2] - _LIT[1]) / (_LIT[0] - _LIT[1]), 0.0, 1.0) ** 2
            skin[k, :, :, 11] = 1.0 - np.array(_SHADED, np.float32)[:, None] * (1.0 - left)
        # Where the lips end, a cheek goes from one to the other; and behind the teeth the mouth ends in a throat.
        down = np.linspace(0.0, 1.0, _CHEEK, dtype=np.float32)[:, None, None]
        cheeks = [skin[0, None, :, end] * (1.0 - down) + skin[1, None, :, end] * down for end in (0, -1)]
        for cheek in cheeks:
            on = cheek[:, -1, :3] - cheek[:, -2, :3]
            cheek[:, -1, :3] += _LAPS * on / np.maximum(np.linalg.norm(on, axis=1, keepdims=True), 1e-9)
            cheek[..., 4:7] = _normals(cheek[..., :3], _INSIDE)
        throat, shares = self._throat.copy(), np.array(_SACK, np.float32)[1:-1, :1]
        over = np.linspace(0.0, 1.0, _THROAT, dtype=np.float32)[:, None]
        top, low = (skin[k, -1, 0, :3] * (1.0 - over) + skin[k, -1, -1, :3] * over for k in range(2))
        top, low = top + np.array((0.0, 0.012, 0.0), np.float32), low - np.array((0.0, 0.018, 0.0), np.float32)
        for row, (share, deep, before) in enumerate(_SACK):
            throat[row, :, :3] = top * (1.0 - share) + low * share
            throat[row, :, 2] += before - _DEEP * deep * self._back
        for end in (0, -1):  # its sides follow the inner edges of the cheeks
            throat[1:-1, end, :3] = skin[0, -1, end, :3] * (1.0 - shares) + skin[1, -1, end, :3] * shares
        throat[..., 4:7] = _normals(throat[..., :3], _INSIDE)
        blade[..., :3] = between(self._tongue, self._tongue_ways, (face.open, face.wide, face.tongue))
        blade[..., 4:7] = _normals(blade[..., :3], None)
        # Where the lips touch there is none, not even under the fur: it would show as a dark dash between two hairs.
        high, low = lips[0, 0], lips[1, 0]
        gap = high[:, 1:2] - low[:, 1:2]
        high, low = (np.where(gap > 0.0, lip, 0.5 * (high + low)) for lip in (high, low))
        over = np.array((0.0, _OVER, 0.0), np.float32) * self._meet * np.clip(gap / _TOUCH, 0.0, 1.0)
        window[..., :3] = np.stack([high + over, *self._web(high, low), low - over])
        window[..., 4:7] = -_normals(window[..., :3], _INSIDE)
        veil = self._veil.copy()
        veil[..., :7] = window[1:-1, :, :7]
        corners = np.concatenate([part.reshape(-1, CORNER) for part in (skin, *cheeks, throat, blade, veil, window)])

        head = bone @ self._tilt
        to = head @ _MIDDLE - view.eye
        right, high, back = (view.axes @ to).tolist()
        per = view.focal / -back  # pixels for each unit
        numbers = np.zeros((MOUTH_ROWS, 4), np.float32)
        numbers[0] = (
            round(view.middle[0] + right * per - side / 2),
            round(view.middle[1] - high * per - side / 2),
            side,
            0.0,
        )
        numbers[1] = (self._hinge[1], self._hinge[2], angle, sunk)
        numbers[2:5] = head
        across = np.linspace(-_WIDEST, _WIDEST, _ACROSS)
        for k in range(2):
            numbers[5:, k] = np.interp(across, lips[k, 0, :, 0], lips[k, 0, :, 1])
        beyond = None
        if self._aside(head, view) > _THROUGH:
            places = veil[..., :3].reshape(-1, 3) @ head[:, :3].T + head[:, 3]
            beyond = float(((view.eye - places) @ view.axes[2]).max()) + _BEYOND
        return Mouth(corners, numbers, beyond)

    def _web(self, upper: Floats, lower: Floats) -> list[Floats]:
        """From one lip to the other."""
        apart = upper - lower
        into = np.cross(np.gradient(upper + lower, axis=0), apart)
        into *= np.sign(np.einsum("ij,ij->i", into, _INSIDE - 0.5 * (upper + lower)))[:, None]
        into /= np.maximum(np.linalg.norm(into, axis=1, keepdims=True), 1e-9)
        side = np.clip((np.abs(upper[:, :1]) - _FROM) / (_TO - _FROM), 0.0, 1.0)
        far = np.linalg.norm(apart, axis=1, keepdims=True) * side * side * (3.0 - 2.0 * side)
        return [upper - share * apart + deep * far * into for share, deep in _WEB]


_INSIDE: Final = np.array((0.0, 1.03, 0.36), np.float32)
# The rows of the throat: how far from the palate to the floor, how far back, and how far under the bones in front of it.
_SACK: Final = (
    (0.0, 0.0, 0.012),
    (0.02, 0.5, 0.0),
    (0.25, 0.95, 0.0),
    (0.5, 1.0, 0.0),
    (0.75, 0.95, 0.0),
    (0.98, 0.5, 0.0),
    (1.0, 0.0, 0.012),
)


def square_of(view: View) -> int:
    """How many pixels wide the square has to be that an open mouth is painted in, whatever the fox does."""
    away = float(np.linalg.norm(view.eye - np.array((0.0, 1.0, 0.0), np.float32))) - _NEAR
    return 32 * math.ceil(_ROOM * view.focal / away / 32.0)


def _corners(*rows: NDArray[Any]) -> Floats:
    result: Floats = np.concatenate([np.asarray(row, np.float32) for row in rows], axis=1)
    return result


def _colour(name: str) -> tuple[float, float, float]:
    return int(name[0:2], 16) / 255, int(name[2:4], 16) / 255, int(name[4:6], 16) / 255


def _triangles(rows: int, columns: int, closed: bool = False) -> NDArray[np.int64]:
    """Two for every field of a grid."""
    i = np.arange(rows * columns).reshape(rows, columns)
    i = np.concatenate([i, i[:, :1]], 1) if closed else i
    a, b, c, d = i[:-1, :-1], i[1:, :-1], i[1:, 1:], i[:-1, 1:]
    return np.stack([a, b, c, a, c, d], -1).reshape(-1, 3)


def _normals(grid: Floats, towards: Floats | None) -> Floats:
    """Of a grid of places: towards a point, or away from the middle of a grid that closes around it."""
    along = np.gradient(grid, axis=0)
    if towards is None:
        across = np.roll(grid, -1, 1) - np.roll(grid, 1, 1)
        wanted = grid - grid.mean(1, keepdims=True)
    else:
        across = np.gradient(grid, axis=1)
        wanted = towards - grid
    normals = np.cross(along, across)
    if float(np.einsum("ijk,ijk->", normals, wanted)) < 0.0:
        normals = -normals
    result: Floats = normals / np.maximum(np.linalg.norm(normals, axis=-1, keepdims=True), 1e-9)
    return result


def load_jaws(file: Path) -> Jaws:
    with np.load(file) as data:
        return Jaws({name: data[name] for name in data.files})
