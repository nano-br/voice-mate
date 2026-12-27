"""How the fox acts: what it does is a list of targets, and springs take it there.

Every channel (an ear, the head, the mouth) follows its target with its own weight, so gestures
overlap, overshoot and settle the way a soft toy does. On top of the stance of the moment come the
mood of its words, breathing, small shifts of weight, blinking, the beats of its own voice and short
clips (a wave, a hop, a yawn). Most of what it feels is in the brows, as with dogs: the one on the
side it looks to goes up, and the inner ends rise when it is sorry or all ears. Where it looks tells what it is at:
it turns its whole head to what it is shown, and away while it thinks, and back to whoever it answers. Plain Python:
about 0.2 ms per frame.
"""

from __future__ import annotations

import math
import random
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Literal

from app.companion.ui.live.fox.geometry import smooth
from app.companion.ui.live.fox.skeleton import Pose, Reach
from app.protocol.live import Mood

Act = Literal["idle", "listening", "noting", "thinking", "speaking", "muted", "sleeping", "sorry"]
Clip = Literal["", "wake", "wave", "hop", "yawn"]
# Open, wide, round, tongue, teeth, press (app/protocol/live.py).
Mouth = tuple[float, float, float, float, float, float]
SHUT: Final[Mouth] = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

_TURN: Final = math.tau
_STEP_S: Final = 0.0085  # the springs are stiff: a slow frame is taken in several steps
_NAP_S: Final = 900.0  # who wakes it after this long, or for the first time, is waved to
_SPOKEN: Final = 0.92  # how far the loudest sound opens it: all the way is for a laugh, a yawn, a fright
# How fast the flesh goes where a sound wants it (Hz): the corners of a mouth are still coming from one sound
# when the jaw is on its way to the next. Lips that have to meet are the quickest: two or three frames.
_FLESH: Final = (8.0, 4.4, 4.4, 9.0, 9.0, 13.0)  # open, wide, round, tongue, teeth, press
# The edges of the eyelids, in radians above the middle of the ball.
# Awake, all of the iris is in sight: a lid that hangs over it, however little, takes the charm out of a face.
_UPPER: Final = 1.06
_LOWER: Final = -0.90
_HIGHEST: Final = 1.24  # however wide it opens them: with a ring of white all around the iris, it would stare
_LOWEST: Final = -0.95
_MEET: Final = -0.40  # where they meet when it sleeps: low, so that the lashes hang like a smile
_MEET_HAPPY: Final = 0.28  # and when it laughs: an arch
_LOOK: Final = (0.52, 0.40)  # radians for a gaze of 1, to the side and up; the head takes a part of it
_START_S: Final = 0.07  # what weighs something does not start from one picture to the next
_CALMS_S: Final = 0.7  # eyes that grew take so long to be themselves again, whatever comes next

# How far head and chest go, radians: with the face to whoever watches, and when it looks aside.
_FACING: Final = (0.22, 0.16, 0.20, 0.12)  # the head to the side, up and down; the chest to the side
_TURNED: Final = (1.0, 0.45, 0.45, 0.17)
# Aside it tilts and nods less: a soft neck that does it all at once folds its fur.
_TILT: Final = 0.12
_NOD: Final = 0.11
# How much of a broad sound is seen in the mouth. The rest of it is in the cheeks: a muzzle has a jaw and no lips that
# could make the shape of a sound, and one that tries looks like a person in a mask.
_BREADTH: Final = 0.25
_FORWARD: Final = 0.88  # and how far forward a round one takes its corners
_OPENS_AN_OH: Final = 0.35  # how much of the "oh" of a surprise a broad sound takes away

# Where every channel rests.
_REST: Final[Mapping[str, float]] = {
    "x": 0,
    "y": 0,
    "squash": 0,
    "hip_pitch": 0,
    "hip_roll": 0,
    "chest_pitch": 0,
    "chest_yaw": 0,
    "chest_roll": 0,
    "head_pitch": 0,
    "head_yaw": 0,
    "head_roll": 0,
    "head_y": 0,
    "shrug": 0,
    "ear_l": 0.15,
    "ear_r": 0.12,
    "ear_fwd_l": 0,
    "ear_fwd_r": 0,
    # the arms (skeleton.Reach): how far along its way each paw is, and a little more or less than that
    "way_l": 0,
    "way_r": 0,
    "paw_l_x": 0,
    "paw_l_y": 0,
    "paw_l_z": 0,
    "paw_r_x": 0,
    "paw_r_y": 0,
    "paw_r_z": 0,
    "elbow_l": 0,
    "elbow_r": 0,
    "wrist_l": 0,
    "wrist_r": 0,
    "tail_wag": 0.05,
    "tail_up": 0,
    "air": 0,  # what it breathes in before it speaks, on top of its slow breath
    # the face
    "eye_l": 1,
    "eye_r": 1,
    "eye_smile": 0,
    "squint": 0,
    "gaze_x": 0,
    "gaze_y": 0,
    "pupil": 0.47,
    "smile": 0.25,
    "open": 0,
    "puff": 0,
    "stretch": 0,
    "bunch": 0,
    "broad": 0,  # its corners further out than the sound asks for
    "loud": 0,  # how much more it opens for the same sound, or less
    "brow_l": 0,
    "brow_r": 0,
    "frown": 0,
    "plead": 0,  # the inner ends of the brows go up
    "swell": 0,  # the eyes grow: a fright, or a plea
    "light": 1.0,
}
# How fast a channel follows (Hz) and how much it swings past its target (1 = not at all).
_WEIGHT: Final[tuple[float, float]] = (2.2, 0.74)
_WEIGHTS: Final[Mapping[str, tuple[float, float]]] = {
    "ear_l": (2.3, 0.30),
    "ear_r": (2.5, 0.30),
    "ear_fwd_l": (2.6, 0.28),
    "ear_fwd_r": (2.4, 0.28),
    "eye_l": (4.5, 1),
    "eye_r": (4.5, 1),
    "eye_smile": (6, 0.95),
    "squint": (5, 1),
    "gaze_x": (11, 0.95),
    "gaze_y": (11, 0.95),
    "pupil": (1.3, 1),
    "smile": (5, 0.95),
    "open": (9, 0.9),
    "puff": (4.8, 0.42),
    "stretch": (5.4, 0.5),
    "bunch": (5.2, 0.5),
    "squash": (4.2, 0.34),
    "y": (3.4, 0.55),
    "brow_l": (5, 0.9),
    "brow_r": (5, 0.9),
    "frown": (4, 1),
    "plead": (3.2, 0.9),
    "swell": (5.5, 0.55),
    "light": (1.2, 1),
    "head_pitch": (2.5, 0.62),
    "head_yaw": (2.1, 0.74),
    "head_roll": (2.0, 0.62),
    "way_l": (1.75, 0.80),  # two arms that did everything together would be a machine's
    "way_r": (1.5, 0.80),
    "elbow_l": (2.6, 0.5),
    "elbow_r": (2.6, 0.5),
    "wrist_l": (3.0, 0.42),
    "wrist_r": (3.0, 0.42),
    "chest_pitch": (1.9, 0.72),
    "chest_yaw": (1.6, 0.8),
    "chest_roll": (1.7, 0.72),
    "tail_wag": (1.2, 1),
    "tail_up": (1.1, 0.7),
    "air": (2.2, 0.9),
}

# Places on the way of a paw where it holds still: 0 is where it hangs.
_OPEN: Final = -4.0  # to the side, the palm up
_HALF_OPEN: Final = -3.0
_ON_THE_BELLY: Final = 2.0  # these three only the left one
_ON_THE_HEART: Final = 3.0
_AT_THE_CHIN: Final = 5.0
_UNDER_THE_CHIN: Final = 0.10  # so much lower is the paw on the heart while it speaks
_RAISED: Final = 5.0  # and these two the right one: up beside the head with its palm out, as if to say "wait"
_WAVING: Final = 6.0  # and the outer end of a wave
_SWING: Final = 1.0  # so many places further is the inner end, where it stands upright beside the cheek

# The ways to hold itself in each act: it goes from one to another every few seconds.
_STANCES: Final[Mapping[Act, tuple[Mapping[str, float], ...]]] = {
    "idle": (
        {"tail_wag": 0.08},
        {"head_roll": 0.06, "ear_l": 0.4, "plead": 0.25, "tail_wag": 0.10},
        {"head_roll": -0.06, "ear_r": 0.4, "tail_wag": 0.07, "way_l": 1},
        {"head_roll": 0.04, "ear_l": 0.3, "ear_r": 0.3, "smile": 0.45, "tail_wag": 0.13, "way_l": _ON_THE_BELLY},
    ),
    "listening": (
        {
            "ear_l": 0.95,
            "ear_r": 0.85,
            "head_roll": 0.21,
            "head_pitch": 0.02,
            "chest_pitch": 0.15,
            "brow_l": 0.9,
            "swell": 0.25,
            "plead": 0.35,
            "pupil": 0.61,
            "smile": 0.2,
            "tail_wag": 0.10,
        },
        {
            "ear_l": 0.85,
            "ear_r": 0.95,
            "head_roll": -0.20,
            "head_pitch": 0.02,
            "chest_pitch": 0.16,
            "brow_r": 0.9,
            "swell": 0.25,
            "plead": 0.35,
            "pupil": 0.61,
            "smile": 0.25,
            "tail_wag": 0.10,
            "way_l": _ON_THE_BELLY,
        },
        {
            "ear_l": 0.95,
            "ear_r": 0.95,
            "head_roll": 0.05,
            "chest_pitch": 0.17,
            "brow_l": 0.7,
            "brow_r": 0.7,
            "swell": 0.25,
            "plead": 0.2,
            "pupil": 0.63,
            "smile": 0.3,
            "tail_wag": 0.12,
        },
    ),
    "noting": (
        {
            "ear_l": 0.85,
            "ear_r": 0.8,
            "head_roll": -0.05,
            "head_pitch": 0.05,
            "head_yaw": -0.10,
            "chest_pitch": 0.04,
            "smile": 0.25,
            "gaze_x": -0.75,
            "gaze_y": -0.75,
            "frown": 0.2,
            "tail_wag": 0.12,
        },
        {
            "ear_l": 0.8,
            "ear_r": 0.9,
            "head_roll": 0.06,
            "head_pitch": 0.03,
            "chest_pitch": 0.05,
            "gaze_x": -0.65,
            "gaze_y": -0.8,
            "smile": 0.3,
            "tail_wag": 0.12,
        },
    ),
    "thinking": (
        {
            "ear_l": 0.05,
            "ear_r": 0.75,
            "head_roll": -0.11,
            "head_pitch": -0.06,
            "head_yaw": 0.10,
            "gaze_x": 0.5,
            "gaze_y": 0.6,
            "squint": 0.35,
            "smile": 0.05,
            "brow_l": 1.0,
            "brow_r": 0.0,
            "frown": 0.25,
            "pupil": 0.43,
            "tail_wag": 0.06,
            "way_l": _AT_THE_CHIN,
        },
        {
            "ear_l": 0.7,
            "ear_r": 0.05,
            "head_roll": 0.11,
            "head_pitch": -0.06,
            "head_yaw": -0.10,
            "gaze_x": -0.5,
            "gaze_y": 0.6,
            "squint": 0.45,
            "smile": 0.05,
            "brow_l": 0.0,
            "brow_r": 1.0,
            "frown": 0.25,
            "pupil": 0.43,
            "tail_wag": 0.06,
        },
    ),
    "speaking": (
        {"ear_l": 0.35, "ear_r": 0.40, "tail_wag": 0.12},
        {"ear_l": 0.45, "ear_r": 0.30, "head_roll": 0.06, "hip_roll": -0.05, "x": 0.02, "tail_wag": 0.15},
        {"ear_l": 0.30, "ear_r": 0.50, "head_roll": -0.06, "hip_roll": 0.05, "x": -0.02, "tail_wag": 0.15},
        {"ear_l": 0.50, "ear_r": 0.50, "chest_pitch": 0.09, "tail_wag": 0.17},
    ),
    "muted": ({"ear_l": -0.9, "ear_r": -0.9, "head_pitch": 0.05, "smile": 0.4, "eye_l": 0, "eye_r": 0},),
    "sleeping": (
        {
            "ear_l": -0.55,
            "ear_r": -0.50,
            "head_pitch": 0.17,
            "head_roll": 0.13,
            "chest_pitch": 0.05,
            "eye_l": 0,
            "eye_r": 0,
            "plead": 0.45,
            "smile": 0.2,
            "tail_wag": 0.0,
        },
    ),
    "sorry": (
        {
            "ear_l": -0.95,  # nothing says it as clearly as the ears
            "ear_r": -0.85,
            "head_roll": 0.11,
            "head_pitch": 0.07,
            "smile": -1.7,  # shut and at rest its mouth goes up to the sides: this is what takes them down
            "brow_l": -0.1,
            "brow_r": -0.1,
            "plead": 1.3,
            "pupil": 0.62,
            "gaze_y": 0.1,
            "tail_wag": 0,
            "way_l": _ON_THE_HEART,
        },
    ),
}

# What its paws tell while it speaks, by the mood of its words. One rests them in every one: a gesture that
# never ends tells nothing.
_GESTURES: Final[Mapping[Mood, tuple[Mapping[str, float], ...]]] = {
    "": (
        {},
        {"way_l": _OPEN},
        {"way_r": _OPEN},
        {"way_l": _OPEN, "way_r": _HALF_OPEN},
        {"way_l": _ON_THE_BELLY},
    ),
    "happy": ({}, {"way_l": _OPEN, "way_r": _HALF_OPEN}, {"way_l": _ON_THE_HEART}, {"way_r": _OPEN}),
    "curious": ({}, {"way_r": _OPEN}, {"way_l": _ON_THE_BELLY}),
    "surprised": ({}, {"way_l": _ON_THE_HEART, "way_r": _RAISED}, {"way_l": _HALF_OPEN, "way_r": _OPEN}),
    "sorry": ({}, {"way_l": _ON_THE_HEART}, {"way_l": _ON_THE_BELLY}),
    "proud": ({}, {"way_l": _ON_THE_HEART}, {"way_l": _HALF_OPEN, "way_r": _OPEN}),
    "calm": ({}, {"way_l": _ON_THE_BELLY}, {"way_r": -3}),
}

# What the mood adds to whatever the face and the body are doing.
_MOODS: Final[Mapping[Mood, Mapping[str, float]]] = {
    "": {},
    "happy": {
        "smile": 0.55,
        "eye_smile": 0.45,
        "brow_l": 0.30,
        "brow_r": 0.30,
        "ear_l": 0.30,
        "ear_r": 0.30,
        "pupil": 0.05,
        "broad": 0.15,
        "tail_wag": 0.14,
    },
    "curious": {
        "head_roll": 0.13,
        "chest_pitch": 0.05,
        "brow_l": 0.85,
        "brow_r": -0.15,
        "swell": 0.30,
        "plead": 0.15,
        "ear_l": 0.45,
        "ear_r": 0.20,
        "ear_fwd_l": 0.25,
        "ear_fwd_r": 0.25,
        "pupil": 0.09,
    },
    "surprised": {
        "head_pitch": 0.06,  # it draws back with the chin in, and its eyes stay on whoever it talks to
        "head_y": 0.030,
        "chest_pitch": -0.19,
        "shrug": 0.026,
        "gaze_y": 0.10,
        "eye_l": 0.70,
        "eye_r": 0.70,
        "swell": 0.60,
        "brow_l": 1.60,
        "brow_r": 1.60,
        "plead": 0.40,
        "ear_l": 1.15,
        "ear_r": 1.15,
        "ear_fwd_l": 0.45,
        "ear_fwd_r": 0.45,
        "pupil": 0.10,  # after the fright, that makes them small
        "smile": -1.15,  # nobody smiles before they know what it is
        "loud": 0.12,
        "broad": -1.0,  # an "oh"
    },
    "sorry": {
        "head_pitch": 0.10,
        "head_roll": 0.10,
        "shrug": 0.012,
        "smile": -2.10,
        "loud": -0.34,
        "swell": 0.45,
        "plead": 1.30,
        "brow_l": -0.15,
        "brow_r": -0.15,
        "ear_l": -1.22,
        "ear_r": -1.15,
        "gaze_y": -0.10,
        "pupil": 0.09,
        "tail_wag": -0.08,
    },
    "proud": {
        "chest_pitch": -0.06,
        "head_pitch": -0.07,
        "smile": 0.50,
        "eye_smile": 0.20,
        "squint": 0.25,
        "brow_l": 0.30,
        "brow_r": 0.30,
        "ear_l": 0.45,
        "ear_r": 0.45,
        "tail_wag": 0.16,
    },
    "calm": {
        "eye_l": -0.14,
        "eye_r": -0.14,
        "smile": 0.20,
        "squint": 0.12,
        "plead": 0.10,
        "ear_l": -0.05,
        "ear_r": -0.05,
        "pupil": 0.05,
        "loud": -0.10,
        "tail_wag": -0.04,
    },
}
# How much of the mood shows in each act: it goes on for a while when the words are over.
_SHOWS: Final[Mapping[Act, float]] = {"speaking": 1.0, "idle": 0.6, "listening": 0.5, "noting": 0.4}
_DUCKS: Final = 0.09  # seconds a surprise takes to reach it: it ducks, its eyes shut, and then it all flies up
_LEAVES: Final = 0.14  # radians a look turns the head, for it to be a look aside and no more a sway
_FAR: Final = 0.21  # so far aside it never is a sway
_HOME: Final = 0.07  # and from there on the head that looked aside faces the front again
_AHEAD: Final = 0.08  # the photographs it learned from have the head a little aside: so much of that it leaves out
_GASPS: Final = 1.6  # and it takes its breath away for so long: "oh!", and a paw on its heart
_BLINK_S: Final = 0.215  # a whole one


@dataclass(slots=True)
class Face:
    """What changes in its face: how far each part of it gives way (fur.py), and what its eyes do (lids.py)."""

    open: float = 0.0  # 1 is a laugh: speech stays below it
    wide: float = 0.0  # its corners out
    tongue: float = 0.0  # its tip behind the upper lip
    press: float = 0.0  # one lip on the other
    smile: float = 0.0
    brow_l: float = 0.0
    brow_r: float = 0.0
    cheeks: float = 0.0
    puff: float = 0.0  # the cheeks full or drawn in, a moment after the jaw
    stretch: float = 0.0  # and drawn down by a mouth that opens
    lift: float = 0.0  # of the nose: the other half of a mouth that opens
    frown: float = 0.0
    plead: float = 0.0
    swell: float = 0.0  # the eyes grow
    upper_l: float = _UPPER  # the edges of the eyelids, radians above the middle of the eye
    upper_r: float = _UPPER
    lower_l: float = _LOWER
    lower_r: float = _LOWER
    gaze_x: float = 0.0  # radians, as the head sees it
    gaze_y: float = 0.0
    pupil: float = 0.47  # of the radius of the iris
    light: float = 1.0


def _held(x: float, low: float, high: float, soft: float) -> float:
    """`x`, that comes to rest softly before it passes `low` or `high`."""
    if x > high - soft:
        return high - soft + soft * math.tanh((x - high + soft) / soft)
    if x < low + soft:
        return low + soft + soft * math.tanh((x - low - soft) / soft)
    return x


def _far(x: float, right: float, left: float) -> float:
    """-1..1 to the side, as far as the head turns there."""
    return max(-1.0, min(1.0, x)) * (left if x > 0 else -right)


def _parted(much: float) -> float:
    """The mouth parts at once: one that is hardly open would be a dark thread across the fur."""
    return max(much, 0.075 + 0.75 * much) * max(0.0, min(1.0, (much - 0.025) / 0.035))


def _said(much: float) -> float:
    """How far a sound opens the mouth: a vowel shows, and what lies between two of them nearly shuts it."""
    much = min(1.0, much / 0.85)
    return _SPOKEN * (much + smooth(much)) / 2


def _shaped(mouth: Mouth) -> tuple[float, ...]:
    """What the flesh is after. A round sound only opens the jaw, far enough to show the tongue: half an "o" would be a
    dark spot between two slits.
    """
    opened, wide, rounded, tongue, teeth, pressed = mouth
    rounded, pressed = smooth((rounded - 0.10) / 0.32), smooth(pressed / 0.45)
    room = rounded * min(0.55, 0.27 + 0.9 * opened)
    return max(_said(opened), room), smooth(wide / 0.60), rounded, tongue, teeth, pressed


class _Spring:
    __slots__ = ("at", "damping", "goal", "speed", "strength")

    def __init__(self, at: float, hertz: float, damping: float) -> None:
        self.at = self.goal = at
        self.speed = 0.0
        self.strength = _TURN * hertz
        self.damping = damping

    def step(self, dt: float) -> None:
        k = self.strength
        self.speed += (k * k * (self.goal - self.at) - 2 * self.damping * k * self.speed) * dt
        self.at += self.speed * dt


class _Drift:
    """Smooth noise in time, for what never quite holds still."""

    def __init__(self, seed: int) -> None:
        self._random = random.Random(seed)
        self._values: dict[int, float] = {}

    def __call__(self, t: float) -> float:
        i = math.floor(t)
        for key in (i, i + 1):
            if key not in self._values:
                self._values[key] = self._random.uniform(-1, 1)
        if len(self._values) > 64:
            self._values = {key: value for key, value in self._values.items() if key >= i - 1}
        a, b = self._values[i], self._values[i + 1]
        return a + (b - a) * smooth(t - i)


class Actor:
    """Set `act`, `level`, `mouth` and `focus`; `step` returns what the puppet looks like then."""

    def __init__(self, seed: int = 7, act: Act = "idle") -> None:
        self._random = random.Random(seed)
        self._drift = [_Drift(seed + i) for i in range(17)]
        self._springs = {name: _Spring(value, *_WEIGHTS.get(name, _WEIGHT)) for name, value in _REST.items()}
        self._tail_end = _Spring(0.0, 1.6, 0.6)
        self._act: Act = act
        self._stance = self._random.randrange(len(_STANCES[act]))
        self._mood: Mood = ""
        self._felt = 0.0  # since the mood changed
        self._spoke = False  # and whether there was a sound since
        self._gesture = 0
        self._next_gesture = 0.0
        self._clip: Clip = ""
        self._clip_t = 0.0
        self._met = False
        self._greets = False
        self._asleep_since = 0.0
        self._t = 0.0
        self._wag = 0.0  # phase of the tail
        self._next_stance = self._random.uniform(2.2, 4.0)
        self._next_look = 0.6
        self._next_blink = 2.0
        self._next_flick = 4.0  # of an ear
        self._blink_t = 9.0
        self._blinked = -9.0  # when the last one began
        self._blinks_again = False
        self._lid = 1.0
        self._look = (0.0, 0.0)
        self._dart = (0.0, 0.0)  # eyes never hold quite still
        self._next_dart = 0.4
        self._glance = False
        self._writing = 0.0
        self._head_speed = (0.0, 0.0, 0.0)
        self._starts: list[tuple[float, dict[str, float]]] = []  # until when, and what it gives a spring in all
        self._aim = (0.0, 0.0)  # where the whole head turns to, radians to its left and up: (0, 0) is who watches
        self._neck = (_Spring(0.0, 1.6, 1.0), _Spring(0.0, 1.9, 1.0))  # the head is heavy
        self._aside_now = False
        self._free = 0.0  # 0..1, how much farther than facing whoever watches it may go
        self._shown = (0.0, 0.0)  # something it has just been shown
        self._shown_until = 0.0
        self._peek = (0.0, 0.0)  # something it heard, or thought it did
        self._peeks_until = 0.0
        self._next_peek = self._random.uniform(4.0, 9.0)
        self._telling: tuple[object, ...] = ()  # what its paws are doing now,
        self._told = 0.0  # for how long,
        self._instead: dict[str, float] = {}  # and what they do instead while the head is turned
        self._wide_eyed = 0.0
        self._swing = 0.0  # of the paw that waves, in places on its way
        self._bend = 0.0  # and of its elbow
        self._startled = 0.0  # 0..1, how much its paws shake out of surprise
        self._glad = 0.0  # and out of joy
        self._heartbeat = 0.0  # radians: of the heart under its paw
        self._shake = {"l": 0.0, "r": 0.0}  # -1..1, where that has them
        self._ways = {"l": 0.0, "r": 0.0}
        self._next_tap = 0.0
        self._taps = False
        self._voice = 0.0  # its own voice, smoothed
        self._loud = 0.0
        self._last_beat = 0.0
        self._tilt = (0.0, 0.0, 0.0)  # where its last strong word took the head: aside, over, down
        self._stroke = (0.0, 0.0, 0.0)  # and the paw that tells something: aside, up, the turn of the wrist
        self._quiet = 0.0  # since it paused
        self._aside = (0.0, 0.0)  # where it looks while it searches for a word
        self._aside_until = 0.0
        self._next_aside = 0.0
        self._breath = 0.0
        self._breaths = 0.0
        self._lips = SHUT  # the mouth it shows
        self._flesh = [_Spring(0.0, hertz, 1.0) for hertz in _FLESH]
        self.level = 0.0  # 0..1, of whoever is speaking
        self.mouth: Mouth = SHUT
        self.focus: tuple[float, float] | None = None  # something to look at, -1..1
        self.reach = (0.0, 0.0)  # how far the head may turn to its right and left, of itself

    @property
    def act(self) -> Act:
        return self._act

    @act.setter
    def act(self, act: Act) -> None:
        if act == self._act:
            return
        before, self._act = self._act, act
        self._stance = self._random.randrange(len(_STANCES[act]))
        self._next_stance = self._t + self._random.uniform(2.2, 4.0)
        self._next_look = self._t + 0.6
        self._next_peek = self._t + self._random.uniform(5.0, 10.0)
        if act == "sleeping":
            self._asleep_since = self._t
            if before != "muted" and self._t > 0:
                self.play("yawn")
        if before == "sleeping":
            self._greets = not self._met or self._t - self._asleep_since > _NAP_S
            self._met = True
            self.play("wake")
        elif act == "listening":  # somebody talks to it, and it likes that
            self._push(pupil=2.4)
        elif act == "speaking":
            self._push(head_pitch=-0.9)
            self._gesture = 0
            self._next_gesture = self._t + self._random.uniform(0.4, 1.2)
            self._next_aside = self._t + self._random.uniform(1.6, 4.0)
            self._quiet = 0.0

    @property
    def mood(self) -> Mood:
        """Of the words it says or has just said."""
        return self._mood

    @mood.setter
    def mood(self, mood: Mood) -> None:
        if mood == self._mood:
            return
        self._mood, self._felt, self._spoke = mood, 0.0, False
        if mood == "surprised":  # and it does not take its eyes off whoever surprised it
            self._push(squash=-1.5, head_pitch=1.0, ear_l=-5, ear_r=-5, brow_l=-16, brow_r=-16)
            if self._blink_t >= _BLINK_S:
                self._blink_t = 0.0
            self._look = (0.0, 0.0)
            self._next_blink = max(self._next_blink, self._t + _GASPS)
            self._next_look = max(self._next_look, self._t + _GASPS)
            self._aside_until, self._next_aside = 0.0, max(self._next_aside, self._t + 2 * _GASPS)
        elif mood == "happy":
            self._push(ear_l=3, ear_r=3, squash=0.3, brow_l=8, brow_r=8)

    @property
    def busy(self) -> bool:
        """In the middle of a clip."""
        return self._clip != ""

    def play(self, clip: Clip) -> None:
        self._clip, self._clip_t = clip, 0.0

    def show(self, x: float, y: float, seconds: float) -> None:
        """Something appeared there, -1..1 like the focus: it turns to it, and then back."""
        self._shown, self._shown_until = (x, y), self._t + seconds

    def nod(self, strength: float = 1.0) -> None:
        """ "I see": it notices something the person said."""
        self._push(head_pitch=1.7 * strength, ear_l=-1.2 * strength, ear_r=-1.2 * strength)
        self._push(brow_l=16 * strength, brow_r=16 * strength)

    def startle(self) -> None:
        """Interrupted: ears up, eyes wide, and it holds its breath."""
        self._push(ear_l=9, ear_r=9, head_pitch=-1.5, squash=0.55)
        self._push(brow_l=34, brow_r=34, eye_l=16, eye_r=16, pupil=-5, swell=22)
        self._next_blink = self._t + 0.9

    def step(self, dt: float) -> tuple[Pose, Face]:
        steps = max(1, math.ceil(dt / _STEP_S))
        for _ in range(steps):
            self._advance(dt / steps)
        return self._pose(), self._face()

    def _push(self, **speeds: float) -> None:
        self._starts.append((self._t + _START_S, speeds))

    def _gather_way(self, dt: float) -> None:
        for until, speeds in self._starts:
            part = min(dt, until - self._t) / _START_S
            for name, speed in speeds.items():
                self._springs[name].speed += speed * part
        self._starts = [start for start in self._starts if start[0] - self._t > dt]

    # --- one step of time -----------------------------------------------------------------------

    def _advance(self, dt: float) -> None:
        if self._starts:
            self._gather_way(dt)
        self._t += dt
        for spring, goal in zip(self._flesh, _shaped(self.mouth), strict=True):
            spring.goal = goal
            spring.step(dt)
        opened, wide, rounded, tongue, teeth, pressed = (max(0.0, min(1.0, spring.at)) for spring in self._flesh)
        self._lips = (opened, wide, rounded, tongue, teeth, pressed)
        t, act, stances = self._t, self._act, _STANCES[self._act]
        if t > self._next_stance and len(stances) > 1:
            self._stance = (self._stance + self._random.randrange(1, len(stances))) % len(stances)
            self._next_stance = t + (
                self._random.uniform(1.5, 2.9) if act == "speaking" else self._random.uniform(3.2, 6.5)
            )
        goals = {**_REST, **stances[self._stance]}
        self._feel(goals, dt)
        self._breathe(goals, dt)
        self._look_around(goals, dt)
        self._blink(dt)
        if t > self._next_flick and act in ("idle", "noting", "thinking", "speaking"):
            side = self._random.choice("lr")
            flick = self._random.choice((-1, 1)) * self._random.uniform(5, 8)
            self._push(**{f"ear_{side}": flick, f"ear_fwd_{side}": self._random.uniform(-4, 4)})
            self._next_flick = t + self._random.uniform(3.0, 8.0)
        if act in ("listening", "noting"):  # the ears breathe with the voice of the person
            goals["ear_l"] += 0.10 * self.level
            goals["ear_r"] += 0.10 * self.level
            goals["head_y"] += 0.010 * self.level
            goals["brow_l"] += 0.25 * self.level
            goals["brow_r"] += 0.25 * self.level
        elif act == "speaking":
            self._speak(goals, dt)
        elif act == "thinking":
            self._tap()
        self._flutter(dt)
        self._pat(goals, dt)
        ease = math.exp(-dt / 0.08)  # a wave that is cut short lets the paw go, it does not drop it
        self._swing, self._bend = self._swing * ease, self._bend * ease
        if self._clip:
            self._play(goals, dt)
        self._follow_the_head(goals)
        self._follow_the_lips(goals)
        self._mind_the_head(goals, dt)
        self._drag_paws(goals, dt)
        for name, spring in self._springs.items():
            spring.goal = goals[name]
            spring.step(dt)
        self._drag_ears()
        wag = self._springs["tail_wag"].at
        self._wag += dt * _TURN * (0.50 + 1.5 * wag)
        self._tail_end.goal = math.sin(self._wag - 0.9)
        self._tail_end.step(dt)

    def _feel(self, goals: dict[str, float], dt: float) -> None:
        """The mood changes what it does, never what it is doing."""
        self._felt += dt
        much = _SHOWS.get(self._act, 0.0)
        if self._mood == "surprised":  # nobody stays surprised
            much *= 1 - 0.68 * smooth((self._felt - _GASPS) / 1.8)
            if self._felt - dt < _DUCKS <= self._felt and much:
                self._push(y=1.65, squash=1.45, head_pitch=-2.25, chest_pitch=-1.6, ear_l=16, ear_r=16)
                self._push(brow_l=52, brow_r=52, eye_l=20, eye_r=20, pupil=-6, swell=16)
            self._spoke = self._spoke or max(self.mouth) >= 0.05
            if much and self._felt < _GASPS and not self._spoke:  # the words need the mouth
                goals.update(open=0.62, broad=-0.4)  # "oh"
        if much:
            for name, more in _MOODS[self._mood].items():
                goals[name] += more * much
        goals["swell"] = self._wide_eyed = max(goals["swell"], self._wide_eyed - dt / _CALMS_S)

    def _breathe(self, goals: dict[str, float], dt: float) -> None:
        asleep, speaking = self._act == "sleeping", self._act == "speaking"
        t, drift = self._t, self._drift
        shocked = (
            _SHOWS.get(self._act, 0.0) * (1 - smooth((self._felt - 1.5) / 2.5)) if self._mood == "surprised" else 0.0
        )
        self._breaths += dt * _TURN * ((0.15 if asleep else 0.18 if self._mood == "calm" else 0.23) + 0.85 * shocked)
        air = math.sin(self._breaths) + 0.25 * math.sin(2 * self._breaths + 0.6)
        self._breath = air * (1.7 if asleep else 0.5 + 0.4 * shocked if speaking else 1.0) + self._springs["air"].at
        much = 0.35 if asleep else 1.0
        goals["x"] += 0.018 * drift[0](t * 0.22) * much
        goals["hip_roll"] += 0.030 * drift[0](t * 0.22 + 0.1) * much
        goals["chest_roll"] -= 0.024 * drift[0](t * 0.22 - 0.1) * much
        goals["head_roll"] += 0.030 * drift[1](t * 0.35) * much
        goals["head_yaw"] += 0.05 * drift[2](t * 0.30) * much
        goals["head_pitch"] += 0.022 * drift[3](t * 0.42) * much + 0.012 * self._breath
        goals["chest_yaw"] += 0.03 * drift[4](t * 0.25) * much
        for side, i in (("l", 5), ("r", 6)):
            goals[f"paw_{side}_y"] += 0.012 * drift[i](t * 0.5) + 0.006 * self._breath
            goals[f"paw_{side}_x"] += 0.010 * drift[i + 2](t * 0.45)

    def _look_around(self, goals: dict[str, float], dt: float) -> None:
        """The gaze jumps, the head follows."""
        t, act, chance = self._t, self._act, self._random
        if t > self._next_look:
            if act == "idle":
                self._look = (
                    chance.choice((0, 0, chance.uniform(-0.9, 0.9))),
                    chance.choice((0, chance.uniform(-0.3, 0.45))),
                )
                self._next_look = t + chance.uniform(1.3, 3.4)
            elif act == "speaking":
                self._look = (
                    chance.choice((0, 0, 0, chance.uniform(-0.6, 0.6))),
                    chance.choice((0, 0, chance.uniform(-0.1, 0.4))),
                )
                self._next_look = t + chance.uniform(0.9, 2.4)
            elif act == "noting":
                self._glance = not self._glance
                self._look = (0.0, 0.0)
                self._next_look = t + (chance.uniform(0.7, 1.1) if self._glance else chance.uniform(1.3, 2.2))
            elif act == "thinking":  # as if the answer were up there, or further along, or in its paw
                x, y = chance.choice(((0.0, 0.0), (0.2, 0.15), (-1.0, 0.05), (-0.35, -0.95)))
                self._look = (math.copysign(x, x * goals["gaze_x"]), y)
                self._next_look = t + chance.uniform(0.7, 1.9)
            else:
                self._look = (chance.uniform(-0.18, 0.18), chance.uniform(-0.1, 0.15))
                self._next_look = t + chance.uniform(0.8, 2.2)
        follows = self.focus is not None and act in ("idle", "listening", "speaking")
        x, y = self.focus if follows and self.focus is not None else self._look
        if act == "listening" and t < self._shown_until:  # the eyes alone: its face stays with whoever speaks to it
            x, y = self._shown
        if act == "speaking" and t > self._next_aside:  # who looks for a word looks away for a moment
            self._aside = (chance.choice((-1, 1)) * chance.uniform(0.35, 0.65), chance.uniform(0.15, 0.45))
            self._aside_until = t + chance.uniform(0.45, 0.85)
            self._next_aside = self._aside_until + chance.uniform(2.8, 6.5)
        if act == "speaking" and t < self._aside_until:
            x, y = self._aside
        if t > self._next_dart:
            self._dart = (chance.uniform(-0.035, 0.035), chance.uniform(-0.03, 0.03))
            self._next_dart = t + chance.uniform(0.3, 1.3)
        self._turn_the_head(goals, dt)
        # Where the whole head turns to, the eyes do not have to go on their own too.
        alone = 1 - 0.85 * min(1.0, abs(self._aim[0]) / 0.30) if act == "idle" else 1.0
        goals["gaze_x"] += alone * x + self._dart[0]
        goals["gaze_y"] += alone * y + self._dart[1]
        goals["brow_l"] += 0.55 * max(0.0, x) + 0.30 * y  # the brow goes where the eyes go
        goals["brow_r"] += 0.55 * max(0.0, -x) + 0.30 * y
        along = 0.35 if act == "thinking" and self._aim[0] else 1.0  # it has turned there already
        goals["head_yaw"] += along * x * 0.20
        goals["head_pitch"] -= along * y * 0.09
        goals["chest_yaw"] += along * x * 0.06
        if act == "noting" and self._glance:  # up from the notes, to the person
            goals.update(gaze_x=0.0, gaze_y=0.05, brow_l=0.6, brow_r=0.6, frown=0.0)
            goals["head_pitch"] -= 0.13
        elif act == "noting":  # a paw that writes in the air
            self._writing += dt
            line = _TURN * self._writing
            goals["paw_r_x"] += 0.050 * math.sin(0.55 * line) + 0.012 * math.sin(4.6 * line)
            goals["paw_r_y"] += 0.012 * math.sin(5.3 * line + 1)
            goals["head_roll"] += 0.02 * math.sin(0.55 * line)

    def _where_to(self, goals: Mapping[str, float]) -> tuple[float, float]:
        """What the whole head turns to: what it is shown, what moves, something it heard. Never while somebody
        speaks to it, and it answers with its face to whoever asked."""
        t, act, chance = self._t, self._act, self._random
        right, left = self.reach
        if self._clip or act in ("sleeping", "muted", "sorry") or not (left or right):
            return 0.0, 0.0
        if t < self._shown_until and act != "listening":
            x, y = self._shown
            return _far(x, right, left), 0.22 * y
        if act == "thinking":  # with the paw at its chin it stays, or the paw would have to go around with it
            way = goals["gaze_x"]
            return (0.0, 0.0) if goals["way_l"] else ((min(left, 0.30) if way > 0 else max(right, -0.26)), 0.13)
        if act != "idle":
            return 0.0, 0.0
        if self.focus is not None:
            self._next_peek = max(self._next_peek, t + 3.0)
            x, y = self.focus
            much = smooth((abs(x) - 0.30) / 0.60)  # what is near the eyes follow alone
            return much * _far(x, right, left), 0.20 * y * much
        if t > self._next_peek:
            again = self._peeks_until and chance.random() < 0.30  # and then to the other side
            side = -math.copysign(1.0, self._peek[0]) if again else chance.choice((-1.0, 1.0))
            far = min(0.49, left if side > 0 else -right)
            self._peek = (side * far * chance.uniform(0.45, 1.0), chance.uniform(-0.10, 0.16))
            self._peeks_until = t + chance.uniform(0.9, 2.4)
            self._next_peek = self._peeks_until + chance.choice((0.0, 1.0, 1.0)) * chance.uniform(7.0, 16.0)
            self._push(**{f"ear_fwd_{'l' if side > 0 else 'r'}": 4.0, "ear_l": 2.0, "ear_r": 2.0})
        return self._peek if t < self._peeks_until else (0.0, 0.0)

    def _turn_the_head(self, goals: dict[str, float], dt: float) -> None:
        """The eyes are there at once. The head gathers way, goes in an arc and leans into the turn, and the body
        comes along: its weight goes to that side, and the chest leans and turns after the head."""
        before, self._aim = self._aim, self._where_to(goals)
        aside = self._aim != (0.0, 0.0)
        # Back from aside the room shrinks slowly: at once, the head would jump to where it ends.
        self._free += (aside - self._free) * min(1.0, dt / (0.05 if aside else 0.45))
        x, y = self._aim
        own = self.focus is None and self._t - self._blinked >= 1.5  # following the mouse never makes it blink
        if own and math.hypot(x - before[0], y - before[1]) > 0.35 and self._mood != "surprised":
            self._next_blink = min(self._next_blink, self._t + 0.05)  # who turns the head far blinks on the way
        goals["gaze_x"] += x / _LOOK[0]
        goals["gaze_y"] += y / _LOOK[1]
        for spring, goal in zip(self._neck, (x, y), strict=True):
            spring.goal = goal
            spring.step(dt)
        yaw, pitch = self._neck[0].at, self._neck[1].at
        way = max(-1.0, min(1.0, self._neck[0].speed / 2.2))
        over = max(-1.0, min(1.0, yaw / 0.60))
        goals["head_yaw"] += 0.80 * yaw
        goals["head_pitch"] += 0.055 * abs(way) - 0.74 * pitch
        goals["head_roll"] += 0.044 * over - 0.060 * way
        goals["chest_yaw"] += 0.16 * yaw
        goals["chest_roll"] -= 0.055 * over
        goals["hip_roll"] -= 0.060 * over
        goals["x"] += 0.075 * over

    def _blink(self, dt: float) -> None:
        ready = self._blink_t >= _BLINK_S  # one that began is always finished
        if ready and self._t > self._next_blink and self._act not in ("sleeping", "muted"):
            self._blink_t, self._blinked = 0.0, self._t
            # twice now and then, never more, and not while it speaks
            self._blinks_again = not self._blinks_again and self._act != "speaking" and self._random.random() < 0.14
            wait = (0.30, 0.42) if self._blinks_again else (1.8, 5.2)
            self._next_blink = self._t + self._random.uniform(*wait)
        self._blink_t += dt
        t = self._blink_t
        if t < 0.055:
            self._lid = 1 - smooth(t / 0.055)
        elif t < 0.085:
            self._lid = 0.0
        else:
            self._lid = smooth((t - 0.085) / 0.13) if t < _BLINK_S else 1.0

    def _speak(self, goals: dict[str, float], dt: float) -> None:
        """The head, the brows and the paws beat on the strong words, and it breathes in where it pauses."""
        level = self.level
        self._quiet = self._quiet + dt if level < 0.06 else 0.0
        if 0.08 < self._quiet < 0.48:
            goals["air"] = 2.0
            goals["head_pitch"] -= 0.025
        self._gesticulate(goals)
        self._voice += (level - self._voice) * min(1.0, dt * (30 if level > self._voice else 7))
        self._loud += (self._voice - self._loud) * min(1.0, dt * 1.6)
        goals["head_pitch"] -= 0.07 * max(0.0, self._voice - 0.35)
        goals["head_y"] += 0.012 * self._voice
        goals["smile"] *= 0.8  # the words need the corners of the mouth
        goals["ear_l"] += 0.16 * (self._voice - 0.4)
        goals["ear_r"] += 0.16 * (self._voice - 0.4)
        goals["paw_l_y"] += 0.03 * self._voice
        goals["paw_r_y"] += 0.03 * self._voice
        holds = 1 - smooth((self._quiet - 0.5) / 0.8)  # as long as it has something to say
        aside, over, down = (much * holds for much in self._tilt)
        goals["head_yaw"] += aside
        goals["head_roll"] += over
        goals["head_pitch"] += down
        goals["hip_roll"] -= 0.45 * over  # the hips go the other way, or it would fall over
        goals["x"] += 0.14 * over
        # A strong word stands out from those before it. The longer there was none, the less it takes: whoever
        # stops moving halfway through a sentence looks as if they had been switched off.
        since = self._t - self._last_beat
        eager = smooth((since - 0.34) / 0.9)
        if since > 0.34 and level > max(0.16, self._loud * (1.22 - 0.42 * eager) + 0.05 * (1 - eager)):
            self._last_beat = self._t
            k = self._random.uniform(0.6, 1.0)
            side = self._random.choice("lr")
            # a strong word takes the head somewhere else, most often to the other side
            back = -math.copysign(1.0, self._tilt[1]) if self._random.random() < 0.75 else 1.0
            over = back * k * self._random.uniform(0.05, 0.12)
            self._tilt = (self._random.uniform(-0.09, 0.09), over, self._random.uniform(-0.03, 0.04))
            self._push(head_pitch=1.5 * k, ear_l=2.2 * k, ear_r=2.2 * k, squash=0.14 * k)
            self._push(chest_pitch=0.5 * k, chest_yaw=-3.0 * over, eye_l=3 * k, eye_r=3 * k)
            self._push(**{f"brow_{side}": 40 * k, f"brow_{'r' if side == 'l' else 'l'}": 24 * k})
            left, right = abs(goals["way_l"]), abs(goals["way_r"])
            side = side if left == right else "l" if left > right else "r"  # the paw that is telling something
            self._push(**{f"paw_{side}_y": 1.15 * k, f"paw_{side}_z": 0.6 * k, f"wrist_{side}": 3.4 * k})
            # and the paw does not come back to where it was: up on one word, down on the next
            up = self._random.uniform(0.045, 0.085) if self._stroke[1] < 0.03 else self._random.uniform(-0.02, 0.01)
            self._stroke = (self._random.uniform(-0.045, 0.045), up, self._random.uniform(-0.30, 0.30))
        if self._mood == "happy":  # and out of joy it squeezes its eyes on it
            goals["eye_smile"] += 0.15 * holds * (1 - smooth((self._t - self._last_beat - 0.20) / 0.35))

    def _gesticulate(self, goals: dict[str, float]) -> None:
        """A gesture begins on a strong word, holds a while, and gives way to another or to none."""
        t, gestures = self._t, _GESTURES[self._mood]
        if self._mood in ("surprised", "sorry") and self._felt < 0.7 * _GASPS:  # a paw on its heart
            self._gesture, self._next_gesture = 1, max(self._next_gesture, t + 0.4)
        now = gestures[self._gesture % len(gestures)]
        if t > self._next_gesture and (t - self._last_beat < 0.03 or t > self._next_gesture + 0.9):
            others = [i for i in range(len(gestures)) if gestures[i] != now]
            self._gesture = 0 if now and self._random.random() < 0.45 else self._random.choice(others)
            now = gestures[self._gesture]
            self._next_gesture = t + (self._random.uniform(1.1, 2.2) if now else self._random.uniform(0.7, 1.8))
        goals.update(now)
        if now.get("way_l") == _ON_THE_HEART:  # under the chin of a face that looks down, never against it
            goals["paw_l_y"] -= _UNDER_THE_CHIN
        aside, up, turn = self._stroke
        for side, i in (("l", 12), ("r", 14)):  # a paw in the air never quite holds still
            much = min(1.0, abs(goals[f"way_{side}"]) / 2)
            goals[f"paw_{side}_y"] += much * (up + 0.022 * self._drift[i](t * 1.7))
            goals[f"paw_{side}_x"] += much * (aside + 0.020 * self._drift[i + 1](t * 1.4))
            goals[f"wrist_{side}"] += much * (turn + 0.16 * self._drift[i](t * 1.7 - 0.25))
            goals[f"elbow_{side}"] += 0.05 * much * self._drift[i + 1](t * 1.4 - 0.15)

    def _flutter(self, dt: float) -> None:
        """Paws in the air shake when it is excited: both at once out of surprise, which is soon over, and one after
        the other out of joy, now and then, while it talks about it."""
        startled = glad = 0.0
        if self._act == "speaking" and not self._clip:
            if self._mood == "surprised":
                startled = smooth((self._felt - 0.45) / 0.2) - smooth((self._felt - 1.2) / 0.7)
            elif self._mood == "happy":
                glad = 0.85 * smooth(0.5 + self._drift[16](self._t * 0.9)) * (1 - smooth((self._quiet - 0.3) / 0.5))
        ease = 1 - math.exp(-dt / 0.08)
        self._startled += (startled - self._startled) * ease
        self._glad += (glad - self._glad) * ease
        fast, slow = _TURN * 4.4 * self._t, _TURN * 2.7 * self._t
        self._shake = {
            "l": self._startled * math.sin(fast) + self._glad * math.sin(slow),
            "r": self._startled * math.sin(fast + 0.8) - self._glad * math.sin(slow),
        }

    def _pat(self, goals: dict[str, float], dt: float) -> None:
        """The paw on its heart feels it beat, fast after a fright, slowly later: it never lies there like a thing."""
        near = 1 - smooth((abs(self._springs["way_l"].at - _ON_THE_HEART) - 0.15) / 0.5)
        fast = 1 - smooth((self._felt - 1.6) / 1.2) if self._mood == "surprised" else 0.0
        self._heartbeat += dt * _TURN * (0.85 + 1.05 * fast)
        beat = near * (1 + 0.5 * fast)
        goals["paw_l_y"] += 0.015 * beat * math.sin(self._heartbeat)
        goals["paw_l_x"] += 0.007 * beat * math.cos(self._heartbeat)
        goals["wrist_l"] += 0.10 * beat * math.sin(self._heartbeat - 0.7)

    def _tap(self) -> None:
        """The paw at the chin taps it now and then, twice."""
        if self._springs["way_l"].at < _AT_THE_CHIN - 0.3:
            self._next_tap, self._taps = self._t + 0.7, False
        elif self._t > self._next_tap:
            self._push(wrist_l=-4.5)
            self._taps = not self._taps
            self._next_tap = self._t + (0.27 if self._taps else self._random.uniform(1.6, 3.4))

    def _follow_the_head(self, goals: dict[str, float]) -> None:
        """The chest gives way to the head, a moment later: they are one body."""
        goals["chest_yaw"] += 0.42 * self._springs["head_yaw"].at
        goals["chest_roll"] += 0.36 * self._springs["head_roll"].at
        goals["chest_pitch"] += 0.20 * self._springs["head_pitch"].at

    def _follow_the_lips(self, goals: dict[str, float]) -> None:
        """The cheeks say what the jaw cannot. They are heavier: they get there later, and swing a little."""
        opened, wide, rounded, _, _, pressed = self._lips
        goals["stretch"] += max(1.12 * opened**0.75, goals["open"])  # a small syllable is seen in them too
        goals["puff"] += 0.95 * pressed + 0.75 * rounded - 0.18 * opened
        goals["bunch"] += 1.25 * wide * self._cheer()

    def _drag_ears(self) -> None:
        """Soft ears lag behind the head."""
        s = self._springs
        turning = s["head_yaw"].speed + s["chest_yaw"].speed
        tilting = s["head_roll"].speed + s["x"].speed * 2
        rising = s["y"].speed * 4 + s["head_pitch"].speed * 0.6
        a, b, c = (now - before for now, before in zip((turning, tilting, rising), self._head_speed, strict=True))
        self._head_speed = (turning, tilting, rising)
        s["ear_l"].speed += -c * 0.55 + b * 0.60
        s["ear_r"].speed += -c * 0.55 - b * 0.60
        s["ear_fwd_l"].speed += -a * 0.55 - c * 0.10
        s["ear_fwd_r"].speed += a * 0.55 - c * 0.10
        for name in ("ear_l", "ear_r"):
            s[name].at = max(-1.25, min(1.35, s[name].at))

    def _mind_the_head(self, goals: dict[str, float], dt: float) -> None:
        """What a paw does with the head turned aside: one that is raised would be in the way of the cheek, and one
        that points at whoever listens would point at nobody. Until the next gesture it does something else. And
        a gesture says its thing and is over: held out for a whole sentence it directs the traffic."""
        telling = (self._gesture, self._mood, self._act, self._clip)
        self._told = self._told + dt if telling == self._telling else 0.0
        if telling != self._telling:
            self._telling, self._instead = telling, {}
        if self._clip:
            return
        yaw = max(self._aim[0], self._neck[0].at, key=abs)
        if goals["way_r"] > 3.5 and yaw > 0.10:
            self._instead["r"] = _OPEN
        if goals["way_l"] < -1.0 and yaw < -0.10:
            self._instead["l"] = 0.0
        if goals["way_r"] < -1.0 and yaw > 0.45:
            self._instead["r"] = 0.0
        for side, way in self._instead.items():
            goals[f"way_{side}"] = way
        if self._act == "speaking":
            holds = 1.0 - smooth((self._told - 1.2) / 1.1)
            for arm in ("way_l", "way_r"):
                if goals[arm] < -1.0:
                    goals[arm] *= holds

    def _drag_paws(self, goals: dict[str, float], dt: float) -> None:
        """A paw comes a little later than its arm: it hangs back, and swings past when the arm stops."""
        for side, before in self._ways.items():
            way = self._springs[f"way_{side}"].at + (self._swing if side == "r" else 0.0)
            speed = (way - before) / dt if dt else 0.0
            self._ways[side] = way
            up = 2 * smooth((way - 1.0) / 3.0) - 1  # where its toes point: down as it hangs, up when it waves
            goals[f"wrist_{side}"] -= up * max(-0.30, min(0.30, 0.017 * speed))
            goals[f"elbow_{side}"] -= up * max(-0.10, min(0.10, 0.004 * speed))

    def _play(self, goals: dict[str, float], dt: float) -> None:
        self._clip_t += dt
        t, clip = self._clip_t, self._clip
        if clip == "wake":
            if t < 0.18:
                goals.update(squash=-0.05, eye_l=0.35, eye_r=0.35, ear_l=0.3, ear_r=0.3)
            elif t < 0.62:
                hop = 0.05 * math.sin(math.pi * min(1.0, (t - 0.18) / 0.40))
                goals.update(squash=0.03, y=hop, ear_l=1.1, ear_r=1.1, smile=1, tail_wag=0.24)
                goals.update(eye_l=1.2, eye_r=1.2, brow_l=1, brow_r=1)
            ends = 1.1
        elif clip == "yawn":
            self._yawn(goals, t)
            ends = 3.9
        else:
            goals.update(smile=1, eye_smile=1, ear_l=0.9, ear_r=0.9, tail_wag=0.28)
            goals.update(brow_l=0.7, brow_r=0.7, frown=0, pupil=0.66)
            goals.update(way_l=0, way_r=0)
            self._gesture, self._next_gesture = 0, self._t + 0.6
            if clip == "wave":
                self._wave(goals, t)
            else:
                goals["head_roll"] += 0.07
            if clip == "hop" and t < 0.95:  # laughing: its eyes are shut before it leaves the floor
                goals.update(eye_l=0, eye_r=0)
                if t > 0.10:
                    goals.update(way_l=_OPEN, way_r=_HALF_OPEN)
            if self._act != "speaking" and 0.15 < t < (2.2 if clip == "wave" else 0.95):
                goals["open"] = 0.30 if clip == "wave" else 0.62  # it is glad with an open mouth, and laughs
            gathers, ducks, high = (0.18, 0.05, 0.055) if clip == "wave" else (0.13, 0.09, 0.085)
            if t < gathers:
                goals["squash"] = -ducks
            elif t < gathers + 0.36:
                goals.update(y=high * math.sin(math.pi * (t - gathers) / 0.36), squash=0.4 * high)
            ends = 2.85 if clip == "wave" else 1.4
        if t > ends:
            greets = clip == "wake" and self._greets and self._act in ("idle", "listening", "speaking")
            self.play("wave" if greets else "")

    def _wave(self, goals: dict[str, float], t: float) -> None:
        """Down a little to gather way, up with the whole side, three wide swings from the elbow, and down again.

        The body and the head lean to the other side, whatever they were doing: the paw is up beside the eyes then,
        and clear of the cheek."""
        gathers = smooth(t / 0.14) - smooth((t - 0.20) / 0.16)
        up = smooth((t - 0.18) / 0.54) - smooth((t - 2.20) / 0.46)
        for name, lean in (("head_roll", -0.135), ("chest_roll", -0.055), ("head_yaw", 0.0)):
            goals[name] += (lean - 0.75 * goals[name]) * up
        goals["way_r"] = _WAVING * up - 0.4 * gathers
        goals["paw_r_y"] += 0.010 * up - 0.045 * gathers
        goals["wrist_r"] -= 0.06 * up
        goals["chest_roll"] += 0.075 * gathers  # it leans on that side, then the side goes up
        goals["head_roll"] += 0.080 * gathers
        goals["shrug"] += 0.018 * gathers + 0.008 * up
        phase = _TURN * 2.0 * (t - 0.74)
        if phase > 0:
            much = 1 - smooth((t - 1.85) / 0.42)
            inwards = 0.5 - 0.5 * math.cos(phase)
            self._swing, self._bend = _SWING * much * inwards, 0.04 * much * inwards
            goals["wrist_r"] += 0.12 * much * inwards
            goals["paw_r_x"] -= 0.030 * much * inwards  # not into the cheek
            goals["head_roll"] += 0.030 * math.sin(phase - 0.8) * much
            goals["chest_roll"] -= 0.022 * math.sin(phase) * much

    def _yawn(self, goals: dict[str, float], t: float) -> None:
        """Before it sleeps: it breathes in with the mouth open and stretches, nods, starts a little, and is gone."""
        wide = smooth(t / 0.70) - smooth((t - 1.30) / 0.50)
        starts = smooth((t - 2.55) / 0.14) - smooth((t - 2.80) / 0.50)
        nods = smooth((t - 1.55) / 0.95) - 0.75 * starts
        goals.update(open=0.84 * wide, smile=0.1)
        goals.update(squint=wide, air=2.4 * wide)
        goals.update(way_l=_OPEN * wide, way_r=_OPEN * wide, chest_pitch=0.05 - 0.10 * wide)
        goals["eye_l"] = goals["eye_r"] = 0.75 * (1 - smooth(t / 0.45)) + 0.62 * starts
        goals["ear_l"] = goals["ear_r"] = -0.5 - 0.3 * wide + 0.35 * starts
        goals["head_pitch"] = 0.07 * smooth(t / 0.15) - 0.22 * wide + 0.11 * nods * (1 - wide)
        goals["head_roll"] = 0.13 * smooth((t - 1.6) / 1.2)
        goals["brow_l"] = goals["brow_r"] = 0.6 * wide + 0.9 * starts
        goals["plead"] = 0.5 * starts

    # --- what it looks like ---------------------------------------------------------------------

    def _looks_aside(self, goes: float) -> bool:
        """Whether the head has turned to something, until it is back. Whoever speaks and listens faces the person
        however much it nods and sways, and a wave or a laugh is nothing it looks at."""
        looks = self._springs["head_yaw"].goal + 0.5 * self._springs["chest_yaw"].goal
        faces = self._clip or self._act in ("speaking", "listening")
        if self._aim[0] or not faces and (abs(goes) > _FAR or self._act == "idle" and abs(looks) > _LEAVES):
            self._aside_now = True
        elif abs(goes) < _HOME:
            self._aside_now = False
        return self._aside_now

    def _limits(self) -> tuple[float, ...]:
        free = self._free
        return tuple(near + (far - near) * free for near, far in zip(_FACING, _TURNED, strict=True))

    def _to_the_side(self, s: Mapping[str, float]) -> tuple[float, float]:
        """How far the chest turns, and the head on it. They stop softly before the neck ends."""
        most, _, _, chests = self._limits()
        chest = max(-chests, min(chests, 0.5 * s["chest_yaw"]))
        head = max(-most, min(most, s["head_yaw"]))
        if self._free > 0.01:
            (right, left), both = self.reach, chest + head
            soft = _held(both, min(right, -_FACING[0]), max(left, _FACING[0]), 0.14)
            head += (soft - both) * min(1.0, 4 * self._free)
        return chest, head

    def _pose(self) -> Pose:
        s = {name: spring.at for name, spring in self._springs.items()}
        wag = s["tail_wag"]
        chest_yaw, head_yaw = self._to_the_side(s)
        _, up, down, _ = self._limits()
        hip_roll = s["hip_roll"] * 0.6
        chest_roll, chest_pitch = max(-0.12, min(0.12, s["chest_roll"] * 0.7)), max(-0.20, min(0.20, s["chest_pitch"]))
        head_pitch, head_roll = max(-up, min(down, s["head_pitch"])), s["head_roll"]
        far = smooth((abs(chest_yaw + head_yaw) - 0.10) / 0.24)
        if far > 0:
            tilts, nods = hip_roll + chest_roll + head_roll, s["hip_pitch"] + chest_pitch + head_pitch
            head_roll += far * (_held(tilts, -_TILT, _TILT, 0.06) - tilts)
            head_pitch += far * (_held(nods, -_NOD, _NOD, 0.05) - nods)
        return Pose(
            x=s["x"] * 0.5,
            y=max(-0.01, s["y"]),
            squash=max(-0.1, min(0.045, s["squash"])),  # no taller than its window
            breath=self._breath,
            hip_pitch=s["hip_pitch"],
            hip_roll=hip_roll,
            chest_pitch=chest_pitch,
            chest_yaw=chest_yaw,
            chest_roll=chest_roll,
            head_pitch=head_pitch,
            head_yaw=head_yaw + _AHEAD,
            head_roll=head_roll,
            head_y=s["head_y"] * 0.6,
            aside=self._looks_aside(goes=chest_yaw + head_yaw),
            ear_l=s["ear_l"],
            ear_r=s["ear_r"],
            ear_fwd_l=s["ear_fwd_l"] * 0.5,
            ear_fwd_r=s["ear_fwd_r"] * 0.5,
            ear_tip_l=s["ear_fwd_l"] * 0.4,
            ear_tip_r=s["ear_fwd_r"] * 0.4,
            shrug=s["shrug"],
            arm_l=self._reach(s, "l"),
            arm_r=self._reach(s, "r"),
            tail=wag * math.sin(self._wag),
            tail_lag=wag * 1.5 * self._tail_end.at,
            tail_up=s["tail_up"],
        )

    def _reach(self, s: Mapping[str, float], side: str) -> Reach:
        way = s[f"way_{side}"] + (self._swing if side == "r" else 0.0)
        shake = self._shake[side] * min(1.0, abs(s[f"way_{side}"]) / 2)
        paw = (s[f"paw_{side}_x"], s[f"paw_{side}_y"] + 0.020 * shake, s[f"paw_{side}_z"])
        bend, turn = s[f"elbow_{side}"] + (self._bend if side == "r" else 0.0), s[f"wrist_{side}"] + 0.17 * shake
        return Reach(way, paw, bend, turn)

    def _face(self) -> Face:
        s = {name: spring.at for name, spring in self._springs.items()}
        opening = self._opening(s)
        gaze_x, gaze_y = self._gaze(s)
        upper_l, lower_l = self._lids(s, "l", gaze_y)
        upper_r, lower_r = self._lids(s, "r", gaze_y)
        blinks = 1 - self._lid  # with the skin around the eyes too
        return Face(
            open=opening,
            wide=self._breadth(s),
            tongue=self._lips[3],
            press=self._lips[5],
            smile=self._corners(s),
            brow_l=max(-0.6, min(1.6, s["brow_l"])) - 0.14 * blinks,
            brow_r=max(-0.6, min(1.6, s["brow_r"])) - 0.14 * blinks,
            cheeks=max(0.0, s["eye_smile"]) * 0.80
            + 0.35 * max(0.0, s["smile"] - 0.3)
            + 0.95 * s["bunch"]
            + 0.16 * blinks,
            puff=max(-1.0, min(1.0, s["puff"])),
            stretch=max(-0.2, min(1.0, s["stretch"])),
            lift=opening,
            frown=max(0.0, s["frown"]),
            plead=max(0.0, min(1.4, s["plead"])),
            swell=max(0.0, min(1.25, s["swell"])),
            upper_l=upper_l,
            upper_r=upper_r,
            lower_l=lower_l,
            lower_r=lower_r,
            gaze_x=gaze_x,
            gaze_y=gaze_y,
            pupil=max(0.28, min(0.80, s["pupil"])),
            light=0.80 + 0.20 * s["light"],
        )

    def _gaze(self, s: Mapping[str, float]) -> tuple[float, float]:
        """The eyes reach what it looks at first and turn back as the head follows."""
        _, up, down, _ = self._limits()
        pitch = max(-up, min(down, s["head_pitch"])) + 0.6 * s["chest_pitch"]
        x, y = _LOOK[0] * s["gaze_x"] - sum(self._to_the_side(s)), _LOOK[1] * s["gaze_y"] + pitch
        return max(-0.50, min(0.50, x)), max(-0.40, min(0.34, y))

    def _lids(self, s: Mapping[str, float], side: str, gaze_y: float) -> tuple[float, float]:
        """Where the edges of the upper and of the lower lid of an eye are.

        The upper one does nearly all there is to do. The lower one of a canine hardly moves: a smile lifts it a little,
        a word never does, and only in a laugh with both eyes shut it goes up to meet the other.
        """
        opened = s[f"eye_{side}"]
        closed = 1 - max(0.0, min(1.0, opened * self._lid))
        happy, squint = max(0.0, min(1.0, s["eye_smile"])), max(0.0, s["squint"])
        upper = _UPPER + 0.09 * s[f"brow_{side}"] + 0.07 * s["plead"] - 0.18 * s["frown"]
        upper += 0.9 * max(0.0, opened - 1) * (1 - happy) - 0.10 * happy - 0.50 * squint
        lower = _LOWER + 0.16 * squint + 0.62 * happy + 0.26 * smooth(happy / 0.45)
        upper, lower = min(_HIGHEST, upper) + 0.60 * gaze_y, max(_LOWEST, lower) + 0.25 * gaze_y
        meet = _MEET + (_MEET_HAPPY - _MEET) * smooth((happy - 0.6) / 0.35)
        upper = max(_MEET, upper + (meet - upper) * closed)
        return upper, min(upper, lower + (meet - lower) * closed)

    def _opening(self, s: Mapping[str, float]) -> float:
        opened, pressed = self._lips[0] * (1 + s["loud"]), self._lips[5]
        shut = smooth(pressed / 0.8)
        return _parted(max(0.0, min(1.0, max(opened, s["open"]) * (1 - shut))))

    def _breadth(self, s: Mapping[str, float]) -> float:
        """How far out the corners of the mouth are: what it feels, and a little of the sound. Under nothing they come
        forward, as those of a dog that howls: an "o" is round because of them, and the jaw stays one straight bone.
        """
        said, rounded = self._lips[1] * _BREADTH * self._cheer(), self._lips[2] * _FORWARD
        broad = max(-1.0, min(1.0, s["broad"]))
        if broad < 0:  # an "oh", and a broad sound still opens it a little
            return -max(rounded, -broad * (1 - _OPENS_AN_OH * self._lips[1]))
        return max(0.0, min(1.0, said + broad * (1 - said))) * (1 - rounded) - rounded

    def _cheer(self) -> float:
        """How much of a grin a broad sound may be: nearly none for who is sorry or was surprised."""
        return 1.0 - 0.55 * max(0.0, min(1.0, -1.4 * self._springs["smile"].at))

    def _corners(self, s: Mapping[str, float]) -> float:
        """How far the corners of the mouth are up, or down: they stay there through every word, whatever the sound."""
        opened, pressed = self._lips[0], self._lips[5]
        smile = s["smile"] * (1 - 0.20 * pressed)
        return smile * (1 - 0.15 * opened if smile > 0 else 1 + 0.30 * opened)
