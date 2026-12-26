"""The bones of the fox: from a pose to the matrices that move its fur.

A bone that did not move is the identity. The fur of an arm goes along its way by itself (fur.py), from hanging to a
paw in the air: the joints of the arm are known at many places of that way, and the bones only add what is small, like
a wrist that comes late.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Final

from app.companion.ui.live.fox.geometry import (
    Mat,
    Vec,
    add,
    length,
    mix,
    rotation,
    stretched,
    sub,
    swing,
    times,
    turn,
    unit,
)

# In the order of the shaders (fur.glsl) and of the bone numbers in the fur.
BONES: Final = (
    "root",
    "hips",
    "chest",
    "head",
    "earL",
    "earL2",
    "earR",
    "earR2",
    "armL",
    "foreL",
    "handL",
    "armR",
    "foreR",
    "handR",
    "tail1",
    "tail2",
    "tail3",
    "tail4",
    "floor",  # its shadow lies there, whatever the rest does
)

_TAIL_SHARE: Final = (0.35, 0.45, 0.55, 0.60)  # how much of a wag each part of the tail takes
_BY_THE_HEAD: Final = (0.66, 0.88)  # a paw this high begins to go with the head, and then does so altogether


@dataclass(slots=True)
class Reach:
    """What an arm does."""

    way: float = 0.0  # the place on its way: 0 hangs, below that it opens to the side, above it the paw goes up
    paw: Vec = (0.0, 0.0, 0.0)  # how far the paw is from where its way has it
    elbow: float = 0.0  # radians in the plane of the picture: a hanging arm goes away from the body
    wrist: float = 0.0


@dataclass(slots=True)
class Pose:
    """What the puppet does now. Angles in radians, lengths in units of the model (it is 1.9 tall)."""

    x: float = 0.0
    y: float = 0.0
    yaw: float = 0.0  # of the whole puppet, as far around as anybody likes
    squash: float = 0.0
    breath: float = 0.0
    hip_pitch: float = 0.0
    hip_roll: float = 0.0
    chest_pitch: float = 0.0
    chest_yaw: float = 0.0
    chest_roll: float = 0.0
    head_pitch: float = 0.0
    head_yaw: float = 0.0
    head_roll: float = 0.0
    head_y: float = 0.0
    aside: bool = False  # it turns to something, rather than moving about where it faces
    ear_l: float = 0.0  # 1 up, -1 folded aside
    ear_r: float = 0.0
    ear_fwd_l: float = 0.0
    ear_fwd_r: float = 0.0
    ear_tip_l: float = 0.0
    ear_tip_r: float = 0.0
    shrug: float = 0.0
    arm_l: Reach = field(default_factory=Reach)
    arm_r: Reach = field(default_factory=Reach)
    tail: float = 0.0
    tail_lag: float = 0.0
    tail_up: float = 0.0


@dataclass(frozen=True)
class Way:
    """The way of an arm: open to the side, hanging, lifted."""

    places: tuple[float, ...]  # told from where it hangs, one after the other; closer where the wrist turns

    def between(self, way: float) -> tuple[int, float]:
        """The known place before this one, and how far it is from there to the next, 0..1."""
        i = max(0, min(len(self.places) - 2, bisect_right(self.places, way) - 1))
        before, after = self.places[i], self.places[i + 1]
        return i, max(0.0, min(1.0, (way - before) / (after - before)))


@dataclass(frozen=True)
class Arm:
    """The way of an arm, and where its shoulder, elbow, wrist and paw are at each of the places that are known."""

    way: Way
    joints: tuple[tuple[Vec, Vec, Vec, Vec], ...]

    def joints_at(self, way: float) -> tuple[Vec, ...]:
        i, t = self.way.between(way)
        return tuple(mix(a, b, t) for a, b in zip(self.joints[i], self.joints[i + 1], strict=True))


class Skeleton:
    def __init__(self, joints: Mapping[str, Vec], left: Arm, right: Arm) -> None:
        self._joints = dict(joints)
        self._left = left
        self._right = right

    def move(self, pose: Pose) -> list[float]:
        """Three rows of four numbers for each bone, in the order of `BONES`."""
        moved: dict[str, tuple[Mat, Vec]] = {}
        turned: dict[str, Mat] = {}  # the same without the breath, which swells a bone and not what hangs from it
        joints = dict(self._joints)

        def child(
            name: str, parent: str, turns: Mat, shift: Vec = (0.0, 0.0, 0.0), swells: Vec = (1.0, 1.0, 1.0)
        ) -> None:
            matrix, origin = moved[parent]
            arm = add(sub(joints[name], joints[parent]), shift)
            turned[name] = times(turned[parent], turns)
            moved[name] = (stretched(turned[name], swells), add(turn(matrix, arm), origin))

        tall = 1 + pose.squash
        wide = 1 / math.sqrt(max(0.3, tall))
        turned["root"] = stretched(rotation(0.0, pose.yaw, 0.0), (wide, tall, wide))
        moved["root"] = (turned["root"], (pose.x, pose.y, 0.0))
        joints["floor"] = joints["root"]
        near = wide * max(0.6, 1 - 1.8 * max(0.0, pose.y))  # a shadow draws in under what jumps
        moved["floor"] = (stretched(rotation(0.0, pose.yaw, 0.0), (near, 1.0, near)), (pose.x, 0.0, 0.0))

        air = pose.breath
        belly = (1 + 0.012 * air, 1 + 0.006 * air, 1 + 0.018 * air)
        child("hips", "root", rotation(pose.hip_pitch, 0.0, pose.hip_roll), swells=belly)
        lungs = (1 + 0.020 * air, 1 + 0.007 * air, 1 + 0.028 * air)
        chest = rotation(pose.chest_pitch, pose.chest_yaw, pose.chest_roll)
        child("chest", "hips", chest, (0.0, 0.004 * air, 0.0), lungs)
        child("head", "chest", rotation(pose.head_pitch, pose.head_yaw, pose.head_roll), (0.0, pose.head_y, 0.0))
        for side, sign, ear, forward, tip in (
            ("L", 1.0, pose.ear_l, pose.ear_fwd_l, pose.ear_tip_l),
            ("R", -1.0, pose.ear_r, pose.ear_fwd_r, pose.ear_tip_r),
        ):
            child("ear" + side, "head", rotation(forward, 0.0, sign * ear * (0.10 if ear >= 0 else 0.62)))
            bent = 0.0 if ear >= 0 else 0.35 * ear
            child("ear" + side + "2", "ear" + side, rotation(tip, 0.0, sign * bent))

        for side, sign, arm, reach in (("L", 1.0, self._left, pose.arm_l), ("R", -1.0, self._right, pose.arm_r)):
            self._move_arm(moved, turned["chest"], joints, side, sign, arm, reach, pose.shrug)

        before = "hips"
        for i, share in enumerate(_TAIL_SHARE):
            late = i / len(_TAIL_SHARE)
            wag = pose.tail * (1 - late) + pose.tail_lag * late
            child(f"tail{i + 1}", before, rotation(0.0, 0.0, (wag + pose.tail_up * 0.5) * share))
            before = f"tail{i + 1}"

        rows: list[float] = []
        for bone in BONES:
            matrix, origin = moved[bone]
            rest = turn(matrix, joints[bone])
            for i in range(3):
                rows += (*matrix[i], origin[i] - rest[i])
        return rows

    def _move_arm(
        self,
        moved: dict[str, tuple[Mat, Vec]],
        body: Mat,
        joints: dict[str, Vec],
        side: str,
        sign: float,
        arm: Arm,
        reach: Reach,
        shrug: float,
    ) -> None:
        """The whole arm turns at the shoulder until the paw is where it should be, and then the elbow and the
        wrist give way."""
        shoulder, elbow, wrist, paw = arm.joints_at(reach.way)
        joints["arm" + side], joints["fore" + side], joints["hand" + side] = shoulder, elbow, wrist

        def carried(bone: str, point: Vec) -> Vec:
            matrix, origin = moved[bone]
            return add(turn(matrix, sub(point, joints[bone])), origin)

        goal = add(paw, reach.paw)
        low, high = _BY_THE_HEAD
        with_head = max(0.0, min(1.0, (paw[1] - low) / (high - low)))
        with_head = with_head**2 * (3 - 2 * with_head)
        at = add(carried("chest", shoulder), (0.0, shrug, 0.0))
        was, now = (
            turn(body, sub(paw, shoulder)),
            sub(mix(carried("chest", goal), carried("head", goal), with_head), at),
        )
        size = max(0.90, min(1.12, length(now) / length(was)))
        matrix = times(swing(unit(was), unit(now)), body)
        matrix = stretched(matrix, (size, size, size))
        for bone, joint, after, bend in (
            ("arm", shoulder, elbow, 0.0),
            ("fore", elbow, wrist, reach.elbow),
            ("hand", wrist, paw, reach.wrist),
        ):
            if bend:
                matrix = times(rotation(0.0, 0.0, sign * bend), matrix)
            moved[bone + side] = (matrix, at)
            at = add(at, turn(matrix, sub(after, joint)))
