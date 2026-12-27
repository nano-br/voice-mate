"""What the fur (fur.py) and the lids (lids.py) share: tables of tufts, and the places between their rows."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

Floats = NDArray[np.float32]
Data = Mapping[str, NDArray[Any]]  # the file of the fur


def rising(low: float, high: float, x: Floats) -> Floats:
    """0 below `low`, 1 above `high` and a soft way between them; `low` may be the higher one."""
    t: Floats = np.clip((x - low) / (high - low), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def straight(bone: Floats) -> Floats:
    """The turn in a bone, without what stretches it along its own axes."""
    result: Floats = bone / np.sqrt(np.einsum("ij,ij->j", bone, bone))
    return result


def between(table: Floats, knots: Sequence[Floats], way: Sequence[float]) -> Floats:
    """A table at a place between its knots, along each of its axes."""
    for axis, at in zip(knots, way, strict=True):
        at = min(max(at, float(axis[0])), float(axis[-1]))
        i = min(len(axis) - 2, int(np.searchsorted(axis, at, "right")) - 1)
        t = (at - float(axis[i])) / float(axis[i + 1] - axis[i])
        table = table[i] * (1.0 - t) + table[i + 1] * t
    return table


@dataclass(frozen=True, slots=True)
class View:
    """From where the fox is looked at, and how large the picture is."""

    axes: Floats  # to the right, up, and back to whoever looks
    eye: Floats
    focal: float  # pixels
    middle: tuple[float, float]  # of the lens, in pixels from the upper left corner
    size: tuple[int, int]


class Bending:
    """A part that bends: the forms it was reduced to, and how much there is of each at every knot of its way. Where
    its tufts are is the middle form and some of each of the others. The graphics card sums that up (settle.frag)."""

    def __init__(self, data: Data, name: str) -> None:
        # Of every tuft its place, its turn (w, x, y, z) and how well it shows.
        self.mean: Floats = data[f"{name}/mean"].astype(np.float32)
        self.forms: NDArray[np.float16] = data[f"{name}/forms"]
        self._table: Floats = data[f"{name}/table"].astype(np.float32)
        self._knots: list[Floats] = [data[f"{name}/axis{k}"].astype(np.float32) for k in range(self._table.ndim - 1)]
        # The middle form and the others, one under the other. To take some tufts out of it costs little, which matters
        # while the fox is turned around: what shows of it changes from one picture to the next.
        self._cube: Floats = np.concatenate([self.mean[None, :, :3], self.forms[:, :, :3]]).astype(np.float32)
        self._places = self._cube.reshape(len(self._cube), -1)

    def of(self, tufts: NDArray[Any]) -> Floats:
        """What `places` needs to know about some of the tufts."""
        result: Floats = self._cube.take(tufts, axis=1).reshape(len(self._cube), -1)
        return result

    def moved(self, own: Floats) -> Floats:
        """What `places` needs to know to find something that goes along with every tuft, `own` away from it."""
        k = len(self.forms)
        much = np.concatenate([np.ones((self._table.size // k, 1), np.float32), self._table.reshape(-1, k)], 1)
        turns = np.concatenate([self.mean[None, :, 3:7], self.forms[..., 3:7]]).reshape(k + 1, -1)
        at = (much @ turns).reshape(-1, 4)
        at /= np.linalg.norm(at, axis=1)[:, None]
        aside = 2.0 * np.cross(at[:, 1:], np.tile(own, (len(much), 1)))
        away = np.tile(own, (len(much), 1)) + at[:, :1] * aside + np.cross(at[:, 1:], aside)
        result: Floats = self._places + np.linalg.pinv(much) @ away.reshape(len(much), -1)
        return result.astype(np.float32)

    def much(self, *way: float) -> Floats:
        """How much there is of each form."""
        return between(self._table, self._knots, way)

    def places(self, much: Floats, of: Floats | None = None) -> Floats:
        """Where all of its tufts are, or only those that somebody asked for (`of`)."""
        forms = self._places if of is None else of
        result: Floats = (much @ forms[1:] + forms[0]).reshape(-1, 3)
        return result

    def texels(self) -> NDArray[np.float16]:
        """As the shader reads it, for each tuft: its middle turn; then for each form its place and how well it shows,
        and its turn. A turn is told as x, y, z, w there."""
        texels = np.empty((len(self.mean), 1 + 2 * len(self.forms), 4), np.float16)
        texels[:, 0] = self.mean[:, [4, 5, 6, 3]]
        texels[:, 1::2] = self.forms[..., [0, 1, 2, 7]].swapaxes(0, 1)
        texels[:, 2::2] = self.forms[..., [4, 5, 6, 3]].swapaxes(0, 1)
        return texels
