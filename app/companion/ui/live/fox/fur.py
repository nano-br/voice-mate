"""The fox as a cloud of soft tufts: one solid animal, that can be looked at from any side.

A tuft is a small blot of colour, long where a hair is long and soft where it ends. It has a place in the model, and a
colour that depends a little on the side it is seen from and on where the light comes from. Most of them only go where
the bones take them (skeleton.py). What bends is another matter: the mouth, the tongue, the lids and the arms were put in
place beforehand at many points of their way, and all those places were reduced to the few forms that explain them best.
Where they are now is the middle form and some of each of the others. How much of each is found out here, for every
picture, and also which tufts are painted, and in which order: from any side about four in ten of them hide behind the
others. The rest is up to the graphics card (settle.frag).

This package is the only one of the companion that needs numpy, and nobody loads it before a fox is shown.
"""

from __future__ import annotations

import json
import math
from bisect import bisect
from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np
from numpy.typing import NDArray

import app.companion
from app.companion.ui.live.fox.acting import Face
from app.companion.ui.live.fox.geometry import Mat, Vec, cross, sub, unit
from app.companion.ui.live.fox.jaws import JAWS, THIN_JAWS, Jaws, Mouth, load_jaws, square_of
from app.companion.ui.live.fox.lids import LID_ROWS, LIDS, Closed, Eyes
from app.companion.ui.live.fox.skeleton import BONES, Arm, Pose, Skeleton, Way
from app.companion.ui.live.fox.tufts import Bending, Data, Floats, View, straight

FILE: Final = Path(app.companion.__file__).parent / "assets" / "fox" / "fur.npz"
THIN: Final = FILE.with_name("fur-thin.npz")  # with fewer tufts, for when the processor has to paint them
WIDTH: Final = 1024  # tufts in a row of the tables on the graphics card
ROWS: Final = 95  # of four numbers each, in the block of the shaders (fur.glsl)
PARTS: Final = 8  # that bend: there is room for so many of them in the block of what bends (settle.frag)
MUCH: Final = 32  # and for so many rows of numbers that say how much there is of their forms
_VERSION: Final = 4
_SAME: Final = 2e-3  # a way that changed by less did not change: that is a twentieth of a pixel
_SORTED: Final = 4e-3  # nor did the order of the tufts, while no bone took them farther or nearer than this
_EVERY: Final = 4  # a new order is worth it for one picture in so many
_FAR: Final = 0.03  # or for every one, while a bone takes them so much farther or nearer
_CHEST, _HEAD, _FLOOR = (BONES.index(name) for name in ("chest", "head", "floor"))
_HOPS: Final = 0.08  # so high its shadow is the palest
_KEPT: Final = 96_000_000  # bytes (`Kept`): a whole turn around it, as the hand does it, takes some 86 million
_REACH: Final = 0.070  # how far into the fur a light behind it comes: the head is about 1 high


@dataclass(frozen=True, slots=True)
class Run:
    """Tufts that follow each other in the tables, move in the same way and hang on the same three bones."""

    kind: str  # "still" when only the bones move it, or the name of a part that bends
    first: int
    count: int
    bones: tuple[int, int, int]

    @property
    def tufts(self) -> slice:
        return slice(self.first, self.first + self.count)


@dataclass(frozen=True)
class Camera:
    """Where the approved pictures of it were taken from. The window looks at it from the same place."""

    angle: float  # degrees around the fox
    high: float
    distance: float
    lens: float  # millimetres, on a 36 mm film
    aim: Vec

    @property
    def eye(self) -> Vec:
        angle = math.radians(self.angle)
        return (self.distance * math.sin(angle) + self.aim[0] * 0.5, self.high, self.distance * math.cos(angle))

    @property
    def axes(self) -> Mat:
        """To its right, up and back to whoever holds it."""
        back = unit(sub(self.eye, self.aim))
        right = unit(cross((0.0, 1.0, 0.0), back))
        return right, cross(back, right), back


class Sides:
    """Which tufts show from which side. This was found out by looking at it from everywhere, whatever it did."""

    def __init__(self, data: Data, numbers: dict[str, Any]) -> None:
        self._seen: NDArray[np.uint8] = data["seen"]  # a bit for each side, tuft after tuft
        self._around: int = numbers["yaws"]
        self._highs = [math.radians(high) for high in numbers["highs"]]
        self._middles: Floats = np.array(numbers["middles"], np.float32)  # of the runs, at rest

    def of(self, number: int, bone: Floats, eye: Floats) -> int:
        """From which one a run is looked at, as its first bone has it: there are so many slices all around, and some
        rows of them, one above the other."""
        middle = bone[:, :3] @ self._middles[number] + bone[:, 3]
        right, up, ahead = ((eye - middle) @ bone[:, :3]).tolist()
        around = int(math.atan2(right, ahead) / math.tau % 1.0 * self._around) % self._around
        return bisect(self._highs, math.atan2(up, math.hypot(right, ahead))) * self._around + around

    def shown(self, run: Run, side: int) -> NDArray[np.intp]:
        """Which of its tufts can be seen from there."""
        return np.flatnonzero(self._seen[run.tufts, side >> 3] >> (side & 7) & 1)


class Kept:
    """What was found out about the runs that only the bones move, for each side they were looked at from: it is the same
    every time, and to find it out again for every side while the fox is turned around takes too long. The sides that
    were not seen for the longest make room for new ones."""

    def __init__(self, room: int) -> None:
        self.room, self.used = room, 0  # bytes
        self._sides: OrderedDict[tuple[int, int], tuple[NDArray[np.intp], Floats]] = OrderedDict()

    def get(self, run: Run, side: int) -> tuple[NDArray[np.intp], Floats] | None:
        found = self._sides.get((run.first, side))
        if found is not None:
            self._sides.move_to_end((run.first, side))
        return found

    def put(self, run: Run, side: int, tufts: NDArray[np.intp], hangs: Floats) -> None:
        self._sides[run.first, side] = tufts, hangs
        self.used += tufts.nbytes + hangs.nbytes
        while self.used > self.room:
            old = self._sides.popitem(last=False)[1]
            self.used -= old[0].nbytes + old[1].nbytes


@dataclass(frozen=True, slots=True, eq=False)
class Part:
    """A run that bends, and where its forms are in what the graphics card gets."""

    run: Run
    bending: Bending
    much: slice  # of the numbers that say how much there is of each
    lid: int  # of which eye, or -1


def framed(camera: Camera, photo: tuple[int, int], width: int, height: int) -> View:
    """The whole of the approved picture, as large as it fits, with the feet of the fox at the lower edge."""
    scale = min(width / photo[0], height / photo[1])
    return View(
        np.asarray(camera.axes, np.float32),
        np.asarray(camera.eye, np.float32),
        camera.lens / 36.0 * max(photo) * scale,
        (width / 2, height - photo[1] * scale / 2),
        (width, height),
    )


class Fur:
    """What there is to know about the tufts, whatever they do. It never changes, so all the foxes share it."""

    def __init__(self, data: Data, jaws: Jaws) -> None:
        self.jaws = jaws
        numbers = json.loads(str(data["numbers"]))
        if numbers["version"] != _VERSION:
            raise RuntimeError(f"the fur is of version {numbers['version']}, not {_VERSION}")
        self.runs = tuple(Run(kind, first, count, (a, b, c)) for kind, first, count, a, b, c in numbers["runs"])
        self.count = len(data["rest"])
        self.rows = -(-self.count // WIDTH)
        self.camera = Camera(**{key: _exact(value) for key, value in numbers["camera"].items()})
        self.photo: tuple[int, int] = (numbers["photo"][0], numbers["photo"][1])
        self.joints = {name: _exact(place) for name, place in numbers["joints"].items()}
        self.arms = tuple(
            Arm(Way(tuple(arm["places"])), tuple(_exact(joints) for joints in arm["joints"])) for arm in numbers["arms"]
        )
        self.tilt: Floats = data["tilt"].astype(np.float32)  # the head of the photographs, from one that looks ahead
        self.lamp: Floats = data["lamp"].astype(np.float32)  # it goes with the camera, for it is the fox that turns
        self.whole, self.least = float(numbers["whole"]), float(numbers["least"])
        self.ways, self.shade = float(numbers["ways"]), float(numbers["shade"])  # what a whole byte stands for
        self.knots: tuple[float, ...] = tuple(numbers["knots"])
        self.faces: tuple[float, ...] = tuple(numbers["rest"])  # degrees from the chest to a head at rest
        self.weights: Floats = data["weights"].astype(np.float32) / 255.0
        self.eyes = Eyes(data, self.tilt)
        self.sides = Sides(data, numbers["sides"])
        self.kept = Kept(_KEPT)
        self.parts = tuple(self._parts(data))
        self.places = self._places(data)
        self.forms, self.finds = self._forms()
        self.shapes = self._shapes(data)
        self.tones = self._tones(data)
        self.shadow: NDArray[np.uint8] = data["shadow"]  # how dark the floor is, from the left and from behind
        self.floor: tuple[float, ...] = tuple(numbers["floor"])  # where that is: left and back, right and front

    def _parts(self, data: Data) -> Iterator[Part]:
        after = 0
        for run in self.runs:
            if run.kind != "still":
                lid = LIDS.index(run.kind) if run.kind in LIDS else -1
                bending = Bending(data, run.kind) if lid < 0 else self.eyes.lids[run.kind].bending
                first, after = after, after + len(bending.forms)
                yield Part(run, bending, slice(first, after), lid)
        if after > 4 * MUCH:
            raise RuntimeError(f"there is no room for {after} forms")

    def _places(self, data: Data) -> Floats:
        """Where every tuft is at rest, before the bones move it, and how well it shows. Of what bends this is only the
        middle form."""
        places = np.zeros((self.rows * WIDTH, 4), np.float32)
        places[: self.count, :3], places[: self.count, 3] = data["rest"], 1.0
        for part in self.parts:
            places[part.run.tufts] = part.bending.mean[:, [0, 1, 2, 7]]
        return places

    def _forms(self) -> tuple[NDArray[np.float16], Floats]:
        """The forms of what bends, tuft after tuft (`Bending.texels`), and four numbers to find those of each part:
        where they would begin for the first tuft of all, how many texels there are for each tuft, the first number of
        `much`, and which lid it is. A lid has a texel more for every tuft: `Lid.own`."""
        tables, finds, after = [], np.zeros((PARTS, 4), np.float32), 0
        for number, part in enumerate(self.parts):
            table = part.bending.texels()
            if part.lid >= 0:
                own = self.eyes.lids[part.run.kind].own.astype(np.float16)
                table = np.concatenate([table, own[:, None]], 1)
            finds[number] = after - part.run.first * table.shape[1], table.shape[1], part.much.start, part.lid
            tables.append(table.reshape(-1, 4))
            after += len(tables[-1])
        forms = np.zeros((-(-after // WIDTH) * WIDTH, 4), np.float16)
        forms[:after] = np.concatenate(tables)
        return forms.reshape(-1, WIDTH, 4), finds

    def carried(self, run: Run, tufts: NDArray[np.intp], places: Floats) -> Floats:
        """How far some of its tufts are from whoever looks is a sum over what this gives and three short rows, one for
        each bone."""
        point = np.concatenate([places, np.ones((len(tufts), 1), np.float32)], 1)
        if len(set(run.bones)) == 1:
            return point
        weights = self.weights.take(run.first + tufts, axis=0)
        result: Floats = (weights[:, :3, None] * point[:, None, :]).reshape(len(tufts), 12)
        return result

    def _shapes(self, data: Data) -> NDArray[np.float16]:
        """Blocks of `rows` rows: the longest side of every tuft and the length of the shortest; the side between them;
        where it was on a face at rest, and 1 if the small expressions move it; its colour and how much it covers."""
        n = self.count
        blocks = np.zeros((4, self.rows * WIDTH, 4), np.float16)
        blocks[0, :n] = data["along"]
        blocks[1, :n, :3] = data["across"]
        blocks[2, :n, :3] = data["old"]
        blocks[2, :n, 3] = data["stirs"]
        for part in self.parts:
            if part.lid >= 0:
                blocks[2, part.run.tufts, 3] = self.eyes.lids[part.run.kind].stirs
        blocks[3, :n] = data["colour"]
        return blocks.reshape(-1, WIDTH, 4)

    def _tones(self, data: Data) -> NDArray[np.uint8]:
        """Blocks of `rows` rows: how much each of the three bones carries, and which three; how the colour changes
        with each of six directions, and in the fourth place, with three blocks more, how what the body does lightens
        or darkens it. 128 is nothing. Behind the last tuft there are places for more, which hang on the first run."""
        n = self.count
        blocks = np.full((10, self.rows * WIDTH, 4), 128, np.uint8)
        blocks[0] = 0
        blocks[0, :n, :3] = data["weights"]
        for number, run in enumerate(self.runs):
            blocks[0, run.tufts, 3] = number
        ways, shade = _unsigned(data["ways"]), _unsigned(data["shade"])
        for k in range(6):
            blocks[1 + k, :n, :3] = ways[:, 3 * k : 3 * k + 3]
            blocks[1 + k, :n, 3] = shade[:, k]
        for k in range(3):
            part = shade[:, 6 + 4 * k : 10 + 4 * k]
            blocks[7 + k, :n, : part.shape[1]] = part
        return blocks.reshape(-1, WIDTH, 4)


def _exact(value: Any) -> Any:  # noqa: ANN401 - whatever JSON has
    """What JSON calls a list is a tuple here."""
    return tuple(_exact(one) for one in value) if isinstance(value, list) else value


def _unsigned(x: NDArray[np.int8]) -> NDArray[np.uint8]:
    return x.view(np.uint8) ^ np.uint8(0x80)


def load_fur(file: Path = FILE) -> Fur:
    """Takes a moment: not for the thread that draws the interface."""
    jaws = load_jaws(FILE.with_name(THIN_JAWS if file == THIN else JAWS))
    with np.load(file) as data:
        return Fur({name: data[name] for name in data.files}, jaws)


@dataclass(frozen=True, slots=True)
class Light:
    """What falls on it besides the light it was photographed in: a colour from behind, and how dark its shadow is."""

    rim: tuple[float, float, float] = (0.0, 0.0, 0.0)
    shadow: float = 0.0


_PLAIN: Final = Light()


@dataclass(frozen=True, slots=True)
class Moment:
    """What the graphics card has to know about a frame, besides what it has already."""

    numbers: Floats  # the block of the shaders (fur.glsl)
    eyes: Floats  # the one of the eyes (eyes.glsl)
    bends: Floats  # and the one of what bends (settle.frag)
    order: NDArray[np.uint32] | None  # the tufts that show, from the farthest to the nearest; none if it is as before
    mouth: Mouth | None  # what an open one shows (jaws.py)
    side: int  # of the square there is for one, in pixels
    beyond: int = 0  # so many of the farthest tufts show through it, for it is looked at from the side


@dataclass(slots=True)
class _Seen:
    """What there is to see of a run."""

    side: int
    tufts: NDArray[np.intp]
    of: Floats | None  # what tells where they are, if they bend (`Bending.places`)


class Coat:
    """The tufts of one fox, wherever it is now."""

    def __init__(self, fur: Fur) -> None:
        self.fur = fur
        self._skeleton = Skeleton(fur.joints, *fur.arms)
        self._was: dict[str, tuple[float, ...]] = {}
        self._lids: dict[str, Closed] = {}
        self._lidded: dict[str, Floats] = {}  # where the tufts of a lid are, while it does not move
        self._bends: Floats = np.zeros((PARTS + MUCH + len(LIDS) * LID_ROWS, 4), np.float32)
        self._bends[:PARTS] = fur.finds
        self._much = self._bends[PARTS : PARTS + MUCH].reshape(-1)  # the same numbers, one after the other
        self._part_of = {part.run.first: part for part in fur.parts}
        self._seen: dict[int, _Seen] = {}
        self._hangs: dict[int, Floats] = {}  # how far that is (`Fur.carried`)
        self._shown: NDArray[np.uint32] = np.empty(0, np.uint32)  # the numbers of all of them
        self._bent: set[Part] = set()  # what has bent since the tufts were last sorted
        self._lines: Floats | None = None  # what the bones said then about how far they are
        self._since = 0  # pictures
        self._keys: NDArray[np.uint16] = np.empty(0, np.uint16)  # how near each of them was then, in this order
        self._scale = (0.0, 1.0)  # from the farthest away, and so many of them for each unit
        joints = np.zeros((16, 4), np.float32)
        joints[: len(fur.runs), :3] = [run.bones for run in fur.runs]
        for number, part in enumerate(fur.parts, 1):
            joints[fur.runs.index(part.run), 3] = number
        self._joints = joints

    def take(self, pose: Pose, face: Face, view: View, light: Light = _PLAIN) -> Moment:
        """The fox in this pose, with this face, looked at from there."""
        fur = self.fur
        bones = np.asarray(self._skeleton.move(pose), np.float32).reshape(-1, 3, 4)
        face, small = fur.eyes.narrowed(face, view, bones), expressions(face)
        face = fur.jaws.seen(face, bones[_HEAD], view)
        self._bend(pose, face, small)
        seen = _towards(view.eye - np.array([0.0, 1.0, 0.0], np.float32))
        numbers = np.zeros((ROWS, 4), np.float32)
        numbers[0:3, :3], numbers[0:3, 3] = view.axes, (*view.size, view.focal)
        numbers[3] = (*view.eye, fur.rows)
        numbers[4] = (*seen, fur.least)
        numbers[5] = (*(fur.lamp @ view.axes), fur.whole)
        numbers[6] = (*view.middle, fur.ways, fur.shade)
        numbers[8:12] = self._shading(pose, face, bones).reshape(4, 4)
        side = square_of(view)
        mouth = fur.jaws.take(face, bones[_HEAD], view, side)
        square = (0.0, 0.0, 0.0) if mouth is None else mouth.numbers[0, :3]
        numbers[12:16] = np.array([*small, face.light, *square], np.float32).reshape(4, 4)
        numbers[16:19, :3], numbers[16, 3] = fur.tilt, fur.jaws.turn * face.open
        numbers[19:76] = bones.reshape(-1, 4)
        numbers[76:92] = self._joints
        numbers[92] = (*light.rim, _REACH * view.focal / float(view.axes[2] @ view.eye))
        numbers[93] = fur.floor
        numbers[94, :2] = light.shadow * (1.0 - 0.45 * min(1.0, max(0.0, pose.y / _HOPS))), 3 * _FLOOR
        eyes = fur.eyes.numbers(face, view, bones, self._lids)
        order, beyond = self._order(bones, view, small), 0
        if mouth is not None and mouth.beyond is not None:
            high, scale = self._scale
            beyond = int(np.searchsorted(self._keys, max(0.0, (high - mouth.beyond) * scale)))
        return Moment(numbers, eyes, self._bends.copy(), order, mouth, side, beyond)

    def _bend(self, pose: Pose, face: Face, small: Floats) -> None:
        """How much there is now of each form of what bends, and what the lids do."""
        ways = {
            "mouth": (face.open, face.wide),
            "tongue": (face.open, face.wide, face.tongue),
            "armL": (pose.arm_l.way,),
            "armR": (pose.arm_r.way,),
        }
        eyes = self.fur.eyes
        for part in self.fur.parts:
            kind = part.run.kind
            if part.lid < 0:
                if not self._moved(kind, ways[kind]):
                    continue
                self._much[part.much] = part.bending.much(*ways[kind])
            else:
                if not self._moved(kind, (*eyes.way(kind, face), *small.tolist())):
                    continue
                lids = eyes.close(kind, face, small)
                self._much[part.much], self._lids[kind] = lids.much, lids
                self._lidded.pop(kind, None)
                first = PARTS + MUCH + part.lid * LID_ROWS
                self._bends[first : first + LID_ROWS] = lids.numbers
            self._bent.add(part)

    def _moved(self, name: str, way: tuple[float, ...]) -> bool:
        was = self._was.get(name)
        if was is not None and all(abs(a - b) < _SAME for a, b in zip(was, way, strict=True)):
            return False
        self._was[name] = way
        return True

    def _shading(self, pose: Pose, face: Face, bones: Floats) -> Floats:
        """What the pose does to the light on the rest of the body: how near each arm is to each knot of its way, where
        the head looks and how open the mouth is. Nothing at rest."""
        knots = self.fur.knots
        o: list[float] = []
        for way in (pose.arm_l.way, pose.arm_r.way):
            at = float(np.interp(way, knots, range(len(knots))))
            o += [max(0.0, 1.0 - abs(at - k)) for k, knot in enumerate(knots) if knot]
        head = straight(bones[_CHEST, :, :3]).T @ straight(bones[_HEAD, :, :3]) @ self.fur.tilt
        yaw = math.degrees(math.atan2(head[0, 2], head[2, 2])) - self.fur.faces[0]
        pitch = math.degrees(math.asin(max(-1.0, min(1.0, -float(head[1, 2]))))) - self.fur.faces[1]
        o += [max(0.0, yaw / 40), max(0.0, -yaw / 40), max(0.0, pitch / 20), max(0.0, -pitch / 20), face.open, 0.0]
        return np.array(o, np.float32)

    def _order(self, bones: Floats, view: View, small: Floats) -> NDArray[np.uint32] | None:
        """Only tufts that lie over each other need it, and those hardly move against each other. The
        same goes for those that begin to show when it turns: at first there is hardly anything of them to see."""
        back = view.axes[2]
        lines = -(back @ bones)  # for each bone: how far away a point that hangs on it is
        lines[:, 3] += back @ view.eye
        self._since += 1
        if self._lines is not None:
            moved = float(np.abs(lines - self._lines).max())
            if (moved < _FAR and self._since < _EVERY) or (moved < _SORTED and not self._bent):
                return None
        self._lines, self._since = lines, 0
        runs, turned, fars = self.fur.runs, False, []
        for number, run in enumerate(runs):
            turned |= self._look(number, run, bones[run.bones[0]], view, small)
            hangs = self._hangs[run.first]
            fars.append(hangs @ lines[list(run.bones)].ravel()[: hangs.shape[1]])
        self._bent.clear()
        if turned:
            self._shown = np.concatenate([run.first + self._seen[run.first].tufts for run in runs]).astype(np.uint32)
        far = np.concatenate(fars)
        low, high = float(far.min()), float(far.max())
        self._scale = high, 65535.0 / max(high - low, 1e-6)
        keys = ((high - far) * self._scale[1]).astype(np.uint16)
        order = np.argsort(keys, kind="stable")  # with numbers this short, numpy counts them
        self._keys = keys.take(order)
        return self._shown.take(order)

    def _look(self, number: int, run: Run, bone: Floats, view: View, small: Floats) -> bool:
        """Finds out what there is to see of a run, and where that is now. True if it is looked at from another side."""
        fur, part, turned = self.fur, self._part_of.get(run.first), False
        side, seen = fur.sides.of(number, bone, view.eye), self._seen.get(run.first)
        if seen is None or seen.side != side:
            turned = True
            kept = fur.kept.get(run, side) if part is None else None
            if kept is not None:
                self._seen[run.first], self._hangs[run.first] = _Seen(side, kept[0], None), kept[1]
                return turned
            tufts = fur.sides.shown(run, side)
            of = part.bending.of(tufts) if part is not None and part.lid < 0 else None
            seen = self._seen[run.first] = _Seen(side, tufts, of)
        elif part not in self._bent:
            return False
        if part is None:
            places = fur.places.take(run.first + seen.tufts, axis=0)[:, :3]
        elif part.lid < 0:
            places = part.bending.places(self._much[part.much], seen.of)
        else:
            lid = self._lidded.get(run.kind)
            if lid is None:
                lid = self._lidded[run.kind] = fur.eyes.lids[run.kind].places(self._lids[run.kind], small)
            places = lid.take(seen.tufts, axis=0)
        self._hangs[run.first] = fur.carried(run, seen.tufts, places)
        if part is None:
            fur.kept.put(run, side, seen.tufts, self._hangs[run.first])
        return turned


def expressions(face: Face) -> Floats:
    """How much there is of each of the small expressions, in the order of the shaders (fur.glsl)."""
    f = face
    return np.array(
        [
            *(max(0.0, f.smile), min(0.0, f.smile), f.press, f.cheeks, f.puff, f.stretch, f.lift),
            *(f.brow_l, f.brow_r, f.plead, f.frown, f.swell),
        ],
        np.float32,
    )


def _towards(v: Floats) -> Floats:
    result: Floats = v / np.linalg.norm(v)
    return result
