"""How the fox acts: whatever is asked of it, it stays sane, and what it feels can be seen."""

from __future__ import annotations

import dataclasses
import itertools
import math
import random
from collections.abc import Iterator
from typing import get_args

import pytest

pytest.importorskip("numpy")

from app.companion.ui.live.fox import acting  # noqa: E402
from app.companion.ui.live.fox.acting import SHUT, Act, Actor, Clip, Face, Mouth  # noqa: E402
from app.companion.ui.live.fox.fur import load_fur  # noqa: E402
from app.companion.ui.live.fox.skeleton import BONES, Pose, Skeleton  # noqa: E402
from app.protocol.live import Mood  # noqa: E402

FRAME_S = 1 / 60
LOUD: Mouth = (1.0, 0.0, 0.0, 0.0, 0.0, 0.0)
MOODS: tuple[Mood, ...] = tuple(mood for mood in get_args(Mood) if mood)


def _numbers(value: object) -> Iterator[float]:
    if isinstance(value, tuple):
        for inner in value:
            yield from _numbers(inner)
    elif isinstance(value, float | int):
        yield value


def _assert_within_limits(pose: Pose, face: Face) -> None:
    numbers = _numbers((dataclasses.astuple(pose), dataclasses.astuple(face)))
    assert all(math.isfinite(number) for number in numbers)
    assert pose.y >= -0.01
    assert -0.1 <= pose.squash <= 0.045 and pose.y < 0.13  # its ears stay in its window
    assert -0.16 <= pose.head_pitch <= 0.20
    assert abs(_turned(pose)) <= 0.22 + 1e-9
    assert abs(pose.chest_pitch) <= 0.20 and abs(pose.chest_yaw) <= 0.12 and abs(pose.chest_roll) <= 0.12
    assert -1.25 <= pose.ear_l <= 1.35 and -1.25 <= pose.ear_r <= 1.35
    for reach in (pose.arm_l, pose.arm_r):
        assert abs(reach.elbow) < 0.6 and abs(reach.wrist) < 0.9
        assert max(abs(way) for way in reach.paw) < 0.2
    assert 0 <= face.open <= 1 and -1 <= face.wide <= 1 and 0 <= face.tongue <= 1  # under nothing, it is round
    assert -1 <= face.puff <= 1 and -0.2 <= face.stretch <= 1 and 0 <= face.lift <= 1
    assert 0 <= face.press <= 1 and 0 <= face.swell <= 1.25 and max(face.brow_l, face.brow_r) <= 1.6
    assert 0 <= face.pupil <= 1
    for upper, lower in ((face.upper_l, face.lower_l), (face.upper_r, face.lower_r)):
        assert -0.4 <= upper and -1.01 <= lower <= upper
        # However wide it opens them, the upper one goes only so far over what it looks at: what stares is not alive.
        assert upper <= acting._HIGHEST + 0.60 * face.gaze_y + 1e-6
    assert abs(face.gaze_x) <= 0.5 and -0.4 <= face.gaze_y <= 0.34


def _turned(pose: Pose) -> float:
    """How far its head is turned away from the person: it always holds it a little aside, so as to look ahead."""
    return pose.head_yaw - acting._AHEAD


def _shut(face: Face) -> bool:
    return face.upper_l - face.lower_l < 0.02 and face.upper_r - face.lower_r < 0.02


def _run(actor: Actor, seconds: float, step: float = FRAME_S) -> Iterator[tuple[Pose, Face]]:
    for _ in range(round(seconds / step)):
        yield actor.step(step)


def _after(actor: Actor, seconds: float) -> tuple[Pose, Face]:
    return list(_run(actor, seconds))[-1]


def _talk(actor: Actor, seconds: float) -> Iterator[tuple[Pose, Face]]:
    """It speaks in syllables, with a strong one now and then."""
    for frame in range(round(seconds / FRAME_S)):
        syllable = frame % 12 < 7
        actor.level = (0.95 if frame // 12 % 5 == 0 else 0.45) if syllable else 0.10
        actor.mouth = LOUD if syllable else SHUT
        yield actor.step(FRAME_S)


# --- whatever happens, it stays within what was photographed ----------------------------------------


@pytest.mark.parametrize("act", get_args(Act))
def test_every_act_can_be_played_from_the_start_and_from_idle(act: Act) -> None:
    for actor in (Actor(act=act), Actor()):
        actor.act = act
        assert actor.act == act
        for pose, face in _run(actor, 8):
            _assert_within_limits(pose, face)


@pytest.mark.parametrize("clip", [clip for clip in get_args(Clip) if clip])
def test_every_clip_is_played_to_its_end(clip: Clip) -> None:
    actor = Actor()
    actor.play(clip)
    assert actor.busy
    for pose, face in _run(actor, 4.0):
        _assert_within_limits(pose, face)
    assert not actor.busy


@pytest.mark.parametrize("mood", get_args(Mood))
def test_every_mood_can_be_spoken_in(mood: Mood) -> None:
    actor = Actor(seed=5, act="speaking")
    actor.mood = mood
    for pose, face in _talk(actor, 20):
        _assert_within_limits(pose, face)


def test_minutes_of_frames_with_changing_acts_moods_and_sounds_stay_within_the_limits() -> None:
    actor = Actor(seed=3)
    acts, moods = get_args(Act), get_args(Mood)
    for frame in range(3 * 60 * 60):
        if frame % (7 * 60) == 0:
            actor.act = acts[(frame // (7 * 60)) % len(acts)]
            actor.focus = (1.0, -1.0) if frame % (14 * 60) else None
            actor.nod()
        if frame % (11 * 60) == 0:
            actor.mood = moods[(frame // (11 * 60)) % len(moods)]
        if frame % (23 * 60) == 0:
            actor.startle()
        loud = frame % 40 < 12
        actor.level, actor.mouth = (1.0, LOUD) if loud else (0.0, SHUT)
        _assert_within_limits(*actor.step(FRAME_S))


@pytest.mark.parametrize("act", get_args(Act))
def test_slow_frames_and_a_long_pause_do_not_blow_the_springs_up(act: Act) -> None:
    actor = Actor(act=act)
    actor.level, actor.mouth = 1.0, LOUD
    actor.startle()
    for step in (0.5, 0.5, 0.5, 10.0, FRAME_S, 0.0, 0.5):
        _assert_within_limits(*actor.step(step))


def test_the_same_seed_and_the_same_time_give_the_same_fox() -> None:
    assert _after(Actor(seed=11), 12) == _after(Actor(seed=11), 12)


# --- its whole head ---------------------------------------------------------------------------------

REACH = (-0.70, 0.49)  # to its right and to its left, as far as it was photographed


def _yaw(pose: Pose) -> float:
    return pose.chest_yaw + _turned(pose)


def _that_turns(act: Act = "idle", seed: int = 0) -> Actor:
    actor = Actor(seed=seed, act=act)
    actor.reach = REACH
    return actor


@pytest.mark.parametrize("way", [-1.0, 1.0])
def test_it_turns_its_whole_head_to_what_it_is_shown_and_then_back(way: float) -> None:
    actor = _that_turns()
    _after(actor, 0.5)
    actor.show(way, 0.0, 1.6)
    pose, face = _after(actor, 1.5)
    assert pose.aside and way * _yaw(pose) > 0.35 and way * face.gaze_x > -0.1
    pose, _face = _after(actor, 2.0)
    assert not pose.aside and abs(_yaw(pose)) < 0.12


def test_who_speaks_turns_to_what_it_shows_and_who_listens_only_has_eyes_for_it() -> None:
    speaker, listener = _that_turns("speaking"), _that_turns("listening")
    for actor in (speaker, listener):
        _after(actor, 0.5)
        actor.show(1.0, 0.0, 1.5)
    turned, _face = _after(speaker, 1.2)
    still, face = _after(listener, 1.2)
    assert turned.aside and _yaw(turned) > 0.3
    assert not still.aside and abs(_yaw(still)) < 0.3 and face.gaze_x > 0.2


@pytest.mark.parametrize("act", get_args(Act))
def test_the_head_never_turns_farther_than_it_was_photographed(act: Act) -> None:
    actor = _that_turns(act)
    for way in (1.0, -1.0, 1.0):
        actor.show(way, 0.4 * way, 1.2)
        for pose, _face in _run(actor, 1.5):
            assert REACH[0] - 0.01 < _yaw(pose) < REACH[1] + 0.01


def test_without_other_photographs_it_moves_as_far_as_the_front_allows() -> None:
    actor = Actor()
    actor.show(1.0, 0.0, 3.0)
    assert all(abs(_turned(pose)) <= 0.22 and abs(pose.chest_yaw) <= 0.12 for pose, _face in _run(actor, 3))


@pytest.mark.parametrize("act", ["speaking", "listening"])
def test_who_speaks_and_listens_keeps_its_face_to_the_person_however_much_it_sways(act: Act) -> None:
    actor = _that_turns(act)
    for mood in MOODS:
        actor.mood = mood
        assert not any(pose.aside for pose, _face in _talk(actor, 12))


def test_who_has_been_thinking_turns_to_the_person_before_it_says_much() -> None:
    aways = []
    for seed in range(6):
        actor = _that_turns("thinking", seed)
        aways.append(any(pose.aside for pose, _face in _run(actor, 6)))
        actor.act = "speaking"
        pose, _face = list(_talk(actor, 1.0))[-1]
        assert not pose.aside
    assert sum(aways) >= 4


def test_who_waits_peeks_at_something_now_and_then() -> None:
    actor = _that_turns(seed=4)
    aside = [pose.aside for pose, _face in _run(actor, 180)]
    turns = sum(now and not before for before, now in itertools.pairwise(aside))
    assert 5 <= turns <= 40 and sum(aside) < 0.4 * len(aside)


def test_from_the_side_a_round_sound_is_the_same_jaw_and_the_same_cheeks() -> None:
    actor = _that_turns()
    actor.mouth = (0.62, 0.0, 1.0, 0.0, 0.0, 0.0)
    _pose, front = _after(actor, 1.0)
    actor.show(1.0, 0.0, 2.0)
    pose, side = _after(actor, 1.6)
    assert pose.aside and front.wide < -0.8 and side.wide == pytest.approx(front.wide, abs=0.02)
    assert front.open > 0.65 and front.puff > 0.55
    assert (side.open, side.puff) == (pytest.approx(front.open, abs=0.02), pytest.approx(front.puff, abs=0.02))


# --- its eyes ---------------------------------------------------------------------------------------


def test_the_eyes_blink_now_and_then() -> None:
    closed = [_shut(face) for _pose, face in _run(Actor(), 60)]
    blinks = sum(now and not before for before, now in zip(closed, closed[1:], strict=False))
    assert 8 <= blinks <= 45
    assert sum(closed) / len(closed) < 0.1


def _blinks_whenever_it_may(monkeypatch: pytest.MonkeyPatch, act: Act) -> list[float]:
    """When it blinks, if whatever it does only now and then happens every time."""
    monkeypatch.setattr(random.Random, "random", lambda _self: 0.0)
    shut = [_shut(face) for _pose, face in _run(Actor(act=act), 40)]
    return [i * FRAME_S for i in range(1, len(shut)) if shut[i] and not shut[i - 1]]


def test_it_blinks_twice_in_a_row_now_and_then_but_never_three_times(monkeypatch: pytest.MonkeyPatch) -> None:
    begins = _blinks_whenever_it_may(monkeypatch, "idle")
    assert min(later - sooner for sooner, later in itertools.pairwise(begins)) < 0.5
    assert all(third - first > 1.5 for first, third in zip(begins, begins[2:], strict=False))


def test_it_never_blinks_twice_in_a_row_while_it_speaks(monkeypatch: pytest.MonkeyPatch) -> None:
    begins = _blinks_whenever_it_may(monkeypatch, "speaking")
    assert len(begins) > 15
    assert all(later - sooner > 1.5 for sooner, later in itertools.pairwise(begins))


def test_a_blink_takes_the_brows_and_the_cheeks_along() -> None:
    faces = [face for _pose, face in _run(Actor(), 12)]
    shut = next(i for i, face in enumerate(faces) if _shut(face))
    assert faces[shut].brow_l < faces[shut - 8].brow_l - 0.05
    assert faces[shut].cheeks > faces[shut - 8].cheeks + 0.05


@pytest.mark.parametrize("act", ["muted", "sleeping"])
def test_a_resting_fox_keeps_its_eyes_closed(act: Act) -> None:
    actor = Actor(act=act)
    list(_run(actor, 1))
    assert all(_shut(face) for _pose, face in _run(actor, 10))


def test_it_looks_towards_what_it_is_shown() -> None:
    left, right = Actor(), Actor()
    left.focus, right.focus = (-1.0, 0.0), (1.0, 0.0)
    assert _turned(_after(left, 1.5)[0]) < -0.1 < 0.1 < _turned(_after(right, 1.5)[0])


def test_the_eyes_get_there_before_the_head_and_the_brow_of_that_side_goes_up() -> None:
    actor = Actor()
    _after(actor, 1.0)
    actor.focus = (1.0, 0.0)
    pose, early = _after(actor, 0.12)
    assert early.gaze_x > 0.3 > 0.15 > _turned(pose)
    pose, late = _after(actor, 1.5)
    assert 0.1 < late.gaze_x < early.gaze_x and _turned(pose) > 0.1
    assert late.brow_l > late.brow_r + 0.3


def test_the_chest_gives_way_to_a_turning_head_and_later() -> None:
    actor = Actor()
    actor.focus = (1.0, 0.0)
    pose, _face = _after(actor, 0.15)
    assert pose.chest_yaw < 0.3 * _turned(pose)
    pose, _face = _after(actor, 1.5)
    assert pose.chest_yaw > 0.02


def test_it_keeps_looking_at_the_person_while_its_head_moves() -> None:
    actor = Actor(act="listening")
    actor.focus = (0.0, 0.0)
    for pose, face in _run(actor, 12):
        assert abs(face.gaze_x + _turned(pose)) < 0.12


def test_who_speaks_looks_away_for_a_moment_now_and_then_but_not_for_long() -> None:
    actor = Actor(act="speaking")
    actor.focus = (0.0, 0.0)
    away = [abs(face.gaze_x + _turned(pose)) > 0.15 for pose, face in _talk(actor, 40)]
    assert 0.03 < sum(away) / len(away) < 0.35


def test_who_thinks_looks_here_and_there() -> None:
    actor = Actor(act="thinking")
    gazes = [(face.gaze_x, face.gaze_y) for _pose, face in _run(actor, 20)]
    assert max(y for _x, y in gazes) - min(y for _x, y in gazes) > 0.3
    assert max(x for x, _y in gazes) - min(x for x, _y in gazes) > 0.3


def test_the_lids_follow_the_gaze_and_meet_in_an_arch_when_it_laughs() -> None:
    up, down = Actor(), Actor()
    up.focus, down.focus = (0.0, 1.0), (0.0, -1.0)
    (_pose, high), (_pose, low) = _after(up, 1.0), _after(down, 1.0)
    assert high.gaze_y > low.gaze_y + 0.3
    assert high.upper_l > low.upper_l + 0.15
    asleep = _after(Actor(act="sleeping"), 3)[1]
    laughing = Actor()
    laughing.play("hop")
    assert asleep.upper_l == pytest.approx(-0.4, abs=0.02)
    assert _after(laughing, 0.7)[1].upper_l > 0.10


def test_only_a_happy_mood_lifts_the_lower_lid_and_never_past_a_third_of_the_eye() -> None:
    lids = {}
    for mood in ("", "happy"):
        actor = Actor(seed=9, act="speaking")
        actor.mood = mood
        frames = [face for _pose, face in _talk(actor, 4.0)]
        lids[mood] = tuple(
            sorted(getattr(face, name) for face in frames)[len(frames) // 2] for name in ("upper_l", "lower_l")
        )
    (upper, lower), (_, happy) = lids[""], lids["happy"]
    assert abs(lower - Face().lower_l) < 0.05 < 0.3 < happy - lower <= (upper - lower) / 3 + 0.03


# --- its mouth and its voice ------------------------------------------------------------------------


def test_the_mouth_opens_with_a_loud_voice_and_closes_in_silence() -> None:
    actor = Actor(act="speaking")
    actor.level, actor.mouth = 0.9, LOUD
    _pose, face = _after(actor, 0.5)
    assert 0.85 < face.open < 0.95  # all the way is for a laugh or a yawn
    actor.level, actor.mouth = 0.0, SHUT
    _pose, face = _after(actor, 1.0)
    assert face.open < 0.02


def test_the_mouth_never_snaps_shut() -> None:
    actor = Actor(act="speaking")
    actor.mouth = LOUD
    _after(actor, 0.5)
    actor.mouth = SHUT
    openings = [face.open for _pose, face in _run(actor, 0.2)]
    assert openings[0] > 0.5
    assert openings[-1] < 0.05


def test_what_lies_between_two_vowels_nearly_shuts_it() -> None:
    actor = Actor(act="speaking")
    openings = []
    for much in (0.25, 0.75):
        actor.mouth = (much, 0.0, 0.0, 0.0, 0.0, 0.0)
        openings.append(_after(actor, 0.5)[1].open)
    assert openings[0] < 0.30 and openings[1] > 0.75


def test_a_round_sound_fills_the_cheeks_and_a_broad_one_goes_a_little_wide() -> None:
    faces = {}
    for name, mouth in (("o", (0.6, 0.0, 1.0, 0.0, 0.0, 0.0)), ("i", (0.2, 1.0, 0.0, 0.0, 0.0, 0.0))):
        actor = Actor(act="speaking")
        actor.mouth = mouth
        faces[name] = _after(actor, 0.4)[1]
    assert faces["o"].wide < -0.8 and faces["o"].open > 0.6 and faces["o"].puff > 0.55
    assert 0.2 < faces["i"].wide < 0.3 and faces["i"].puff < 0.05  # a canine jaw has no lips to make the sound with


def test_a_soft_o_gets_the_jaw_and_the_cheeks_of_a_whole_one() -> None:
    faces = []
    for rounded in (0.56, 1.0):
        actor = Actor(act="speaking")
        actor.mouth = (0.4, 0.0, rounded, 0.0, 0.0, 0.0)
        faces.append(_after(actor, 0.5)[1])
    soft, whole = faces
    assert soft.open > 0.5 and soft.puff > 0.6 and soft.wide < -0.8
    assert soft.wide == pytest.approx(whole.wide, abs=0.01)
    assert (soft.open, soft.puff) == (pytest.approx(whole.open, abs=0.01), pytest.approx(whole.puff, abs=0.01))


def test_the_mouth_glides_from_a_broad_sound_to_a_round_one() -> None:
    actor = Actor(act="speaking")
    actor.mouth = (0.4, 1.0, 0.0, 0.0, 0.0, 0.0)
    before = _after(actor, 0.5)[1]
    actor.mouth = (0.4, 0.0, 1.0, 0.0, 0.0, 0.0)
    faces = [before, *(face for _pose, face in _run(actor, 0.4))]
    wides, puffs = [face.wide for face in faces], [face.puff for face in faces]
    way = wides[0] - wides[-1]
    assert max(a - b for a, b in itertools.pairwise(wides)) < 0.21 * way  # a fifth of it in one frame, at most
    assert max(b - a for a, b in itertools.pairwise(puffs)) < 0.14
    assert wides[10] < -0.8 and puffs[10] > 0.55  # and still in time for a short one
    assert wides[0] > 0.2 and wides[-1] < -0.85 and puffs[-1] > 0.6


def test_a_round_sound_opens_far_enough_to_show_the_tongue_however_little_there_is_to_it() -> None:
    actor = Actor(act="speaking")
    actor.mouth = (0.08, 0.0, 0.6, 0.0, 0.0, 0.0)
    little = _after(actor, 0.5)[1]
    assert 0.32 < little.open < 0.38 and little.puff > 0.6 and little.wide < -0.8
    actor.mouth = (0.40, 0.0, 0.6, 0.0, 0.0, 0.0)
    whole = _after(actor, 0.5)[1]
    assert whole.open > 0.5 and whole.wide < -0.8
    actor.mouth = (0.08, 0.0, 0.6, 0.0, 0.0, 1.0)
    assert _after(actor, 3 * FRAME_S)[1].open == 0  # but not while the lips have to meet


@pytest.mark.parametrize("mood", get_args(Mood))
def test_a_round_sound_is_an_open_jaw_in_every_mood(mood: Mood) -> None:
    """With no lips to round, the jaw is what is seen of an "o": far enough for the tongue."""
    least = 0.23 if mood == "sorry" else 0.29  # who is sorry hardly dares to open its mouth
    for sound in ((0.08, 0.0, 0.6, 0.0, 0.0, 0.0), (0.25, 0.0, 0.67, 0.0, 0.0, 0.0), (0.55, 0.0, 0.8, 0.0, 0.0, 0.0)):
        actor = Actor(seed=2, act="speaking")
        actor.mood = mood
        _after(actor, 2.0)
        actor.level, actor.mouth = sound[0], sound
        face = _after(actor, 0.6)[1]
        assert face.open > least and face.puff > 0.5, (sound, face.open, face.puff)


@pytest.mark.parametrize(
    ("sound", "fuller", "rounder"), [(0.08, 0.0, 0.0), (0.25, 0.34, 0.40), (0.45, 0.73, 0.88), (1.0, 0.73, 0.88)]
)
def test_a_sound_is_round_or_it_is_not(sound: float, fuller: float, rounder: float) -> None:
    """Told by how much fuller the cheeks are, and how much farther forward the corners, than for the same sound that is
    not round at all."""
    faces = []
    for rounded in (0.0, sound):
        actor = Actor(act="speaking")
        actor.mouth = (0.4, 0.0, rounded, 0.0, 0.0, 0.0)
        faces.append(_after(actor, 0.5)[1])
    plain, said = faces
    assert said.puff - plain.puff == pytest.approx(fuller, abs=0.04)
    assert plain.wide - said.wide == pytest.approx(rounder, abs=0.04)


@pytest.mark.parametrize("pressed", [0.5, 1.0])
def test_lips_that_have_to_meet_do_it_soon_and_all_the_way_but_not_from_one_frame_to_the_next(pressed: float) -> None:
    actor = Actor(act="speaking")
    actor.mouth = LOUD
    before = _after(actor, 0.5)[1].open
    actor.mouth = (0.3, 0.0, 0.0, 0.0, 0.0, pressed)
    faces = [face for _pose, face in _run(actor, 5 * FRAME_S)]
    assert 0.2 * before < faces[0].open < 0.8 * before
    assert faces[3].open == 0 and faces[4].press > 0.9


def test_a_short_sound_of_the_lips_still_brings_them_together() -> None:
    """The shortest "p" of the real voice: 80 ms, and never quite as hard as it gets."""
    actor = Actor(act="speaking")
    actor.mouth = (0.6, 0.4, 0.0, 0.0, 0.0, 0.0)
    _after(actor, 0.5)
    opens = []
    for frame in range(12):
        pressed = 0.54 * max(0.0, math.sin(math.pi * frame * FRAME_S / 0.08)) if frame * FRAME_S < 0.08 else 0.0
        actor.mouth = (0.6, 0.4, 0.0, 0.0, 0.0, pressed)
        opens.append(actor.step(FRAME_S)[1].open)
    assert min(opens) == 0 and opens[-1] > 0.4


def test_a_mouth_that_hardly_opens_is_a_mouth_and_not_a_thread() -> None:
    actor = Actor(act="speaking")
    actor.level, actor.mouth = 0.5, (0.02, 0.0, 0.0, 0.0, 0.0, 0.0)
    assert _after(actor, 0.5)[1].open == 0
    actor.mouth = (0.1, 0.0, 0.0, 0.0, 0.0, 0.0)
    assert 0.12 < _after(actor, 0.5)[1].open < 0.2


def test_the_smile_stays_while_it_speaks() -> None:
    smile = {}
    for name, mouth in (("shut", SHUT), ("a", LOUD), ("o", (0.6, 0.0, 1.0, 0.0, 0.0, 0.0)), ("m", (0.0,) * 5 + (1.0,))):
        actor = Actor(seed=2, act="speaking")
        actor.mood = "happy"
        actor.mouth = mouth
        smile[name] = _after(actor, 1.0)[1].smile
    assert smile["shut"] > 0.6
    for name in ("a", "o", "m"):  # its corners give way a little, at most
        assert 0.75 * smile["shut"] < smile[name] < 0.95 * smile["shut"], name


def test_the_cheeks_come_after_the_jaw_and_swing_past_it() -> None:
    actor = Actor(act="speaking")
    _after(actor, 1.0)
    actor.mouth = LOUD
    faces = [face for _pose, face in _run(actor, 0.6)]
    half = next(face for face in faces if face.open > 0.5)
    assert half.stretch < 0.7 * half.open
    assert max(face.stretch for face in faces) > 0.95


def test_a_broad_sound_pushes_the_cheeks_up_and_a_mouth_that_opens_lifts_the_nose() -> None:
    faces = []
    for mouth in (SHUT, (0.2, 1.0, 0.0, 0.0, 0.0, 0.0), LOUD):
        actor = Actor(act="speaking")
        actor.mouth = mouth
        faces.append(_after(actor, 0.6)[1])
    shut, broad, opened = faces
    assert broad.cheeks > shut.cheeks + 0.4
    for face in (broad, opened):  # the words never move the lower lid
        assert (face.lower_l, face.lower_r) == (pytest.approx(shut.lower_l), pytest.approx(shut.lower_r))
    assert opened.lift > 0.8 > 0.05 > shut.lift


def test_a_round_sound_fills_the_cheeks_after_the_jaw_and_a_broad_one_does_not() -> None:
    faces = []
    for mouth in ((0.5, 0.0, 1.0, 0.0, 0.0, 0.0), (0.5, 1.0, 0.0, 0.0, 0.0, 0.0)):
        actor = Actor(act="speaking")
        _after(actor, 0.5)
        actor.mouth = mouth
        faces.append([face for _pose, face in _run(actor, 0.5)])
    rounded, broad = faces
    assert rounded[-1].puff > 0.55 and rounded[-1].wide < -0.8 and max(face.wide for face in rounded) <= 0
    assert min(face.wide for face in broad) >= 0
    assert max(face.puff for face in broad) < 0.05
    opens = next(i for i, face in enumerate(rounded) if face.open > 0.4)
    assert rounded[opens].puff < 0.3  # they weigh more than the jaw


@pytest.mark.parametrize("mood", get_args(Mood))
def test_no_sound_and_no_mood_gives_it_the_lips_of_a_person(mood: Mood) -> None:
    """It has the mouth of a canine: a jaw, cheeks and a tongue. No pout: for a round mouth the corners only come forward,
    and never farther than for a whole "o". Only the "oh" of a surprise is all of that."""
    assert "pout" not in {field.name for field in dataclasses.fields(Face)}
    actor = Actor(seed=2, act="speaking")
    actor.mood = mood
    actor.level = 1.0
    steps = (-1.0, -0.5, 0.0, 0.5, 1.0)
    least = -1.0 if mood == "surprised" else -acting._FORWARD
    for opened, wide, rounded in itertools.product(steps, steps, steps):
        actor.mouth = (opened, wide, rounded, 0.0, 0.0, 0.0)
        for _pose, face in _run(actor, 0.1):
            assert least - 1e-6 <= face.wide <= 1, (opened, wide, rounded, face.wide)


def test_the_paw_on_its_heart_stays_under_the_chin_while_it_speaks_fondly(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never higher than the place that was agreed on: so much under where the heart alone would have it."""

    def heights() -> list[float]:
        actor = Actor(seed=1, act="speaking")
        actor.mood = "sorry"
        _after(actor, 0.8)
        return [pose.arm_l.paw[1] for pose, _face in _talk(actor, 0.8) if abs(pose.arm_l.way - 3.0) < 0.2]

    under = acting._UNDER_THE_CHIN
    lowered = heights()
    monkeypatch.setattr(acting, "_UNDER_THE_CHIN", 0.0)
    on_the_heart = heights()
    assert under >= 0.08 and len(lowered) > 20
    assert max(lowered) < max(on_the_heart) - 0.8 * under


def test_the_cheeks_fill_with_pressed_lips() -> None:
    actor = Actor(act="speaking")
    actor.mouth = (0.0, 0.0, 0.0, 0.0, 0.0, 1.0)
    assert _after(actor, 0.5)[1].puff > 0.5


def test_it_breathes_in_where_it_pauses() -> None:
    actor = Actor(act="speaking")
    list(_talk(actor, 2.0))
    actor.level, actor.mouth = 0.0, SHUT
    before = actor.step(FRAME_S)[0].breath
    pauses = [pose.breath for pose, _face in _run(actor, 0.45)]
    assert max(pauses) > before + 0.8


def test_the_brows_mark_the_strong_words() -> None:
    quiet, strong = Actor(seed=2, act="speaking"), Actor(seed=2, act="speaking")
    for actor in (quiet, strong):
        _after(actor, 1.0)
    quiet.level = 0.05
    strong.level = 0.9
    a, b = (max(max(face.brow_l, face.brow_r) for _pose, face in _run(actor, 0.25)) for actor in (quiet, strong))
    assert b > a + 0.2


def _say(actor: Actor, seconds: float, level: float = 0.5) -> Iterator[tuple[Pose, Face]]:
    """It speaks in syllables of which none is louder than the others."""
    for frame in range(round(seconds / FRAME_S)):
        syllable = frame % 12 < 7
        actor.level, actor.mouth = (level, LOUD) if syllable else (0.1, SHUT)
        yield actor.step(FRAME_S)


def test_the_head_goes_somewhere_else_with_the_words_to_the_end_of_a_long_sentence() -> None:
    for seed in range(4):
        rolls = [pose.head_roll for pose, _face in _say(Actor(seed=seed, act="speaking"), 9.0)]
        seconds = [rolls[at : at + 60] for at in range(60, len(rolls), 60)]
        places = [sum(second[-20:]) / 20 for second in seconds]
        assert min(max(second) - min(second) for second in seconds) > 0.012, seed
        assert max(places) - min(places) > 0.10, seed
        assert sum(abs(a - b) > 0.02 for a, b in itertools.pairwise(places)) >= 4, seed


def test_the_paw_that_tells_something_goes_somewhere_else_with_the_words() -> None:
    for seed in range(4):
        actor = Actor(seed=seed, act="speaking")
        actor.mood = "sorry"
        _after(actor, 0.3)
        paws = [pose.arm_l.paw for pose, _face in _say(actor, 1.2)]
        for way in (0, 1):
            assert max(paw[way] for paw in paws) - min(paw[way] for paw in paws) > 0.012, (seed, way)


def test_the_paw_goes_up_on_one_strong_word_and_down_on_the_next(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(random.Random, "uniform", lambda _self, low, high: (low + high) / 2)  # nothing by chance
    actor = Actor(act="speaking")
    actor.mood = "sorry"
    _after(actor, 0.3)
    heights = [pose.arm_l.paw[1] for pose, _face in _say(actor, 1.3)][20:]
    assert max(heights) - min(heights) > 0.05


def test_a_paw_in_the_air_never_quite_holds_still() -> None:
    for seed in range(4):
        actor = Actor(seed=seed, act="speaking")
        actor.mood = "sorry"  # a paw on its heart
        _after(actor, 1.0)
        held = [pose.arm_l for pose, _face in _run(actor, 0.5)]
        assert all(reach.way > 2.9 for reach in held)
        turns = [reach.wrist for reach in held]
        assert max(turns) - min(turns) > 0.02, seed


def _lying_paw(mood: Mood) -> list[float]:
    """How high the paw on its heart is, frame by frame, once it lies there and nobody says a word."""
    actor = Actor(seed=3, act="speaking")
    actor.mood = mood
    _after(actor, 0.8)
    held = [pose.arm_l for pose, _face in _run(actor, 0.7)]
    assert all(abs(reach.way - 3.0) < 0.2 for reach in held)
    return [reach.paw[1] for reach in held]


def test_the_paw_on_its_heart_feels_it_beat_and_fast_after_a_fright(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(acting._Drift, "__call__", lambda _self, _t: 0.0)  # nothing else moves it
    monkeypatch.setattr(Actor, "_flutter", lambda _self, _dt: None)
    sorry, surprised = (_lying_paw(mood) for mood in ("sorry", "surprised"))
    assert max(sorry) - min(sorry) > 0.012 and max(surprised) - min(surprised) > 0.012
    turns = [
        sum((b - a) * (c - b) < 0 for a, b, c in zip(way, way[1:], way[2:], strict=False)) for way in (sorry, surprised)
    ]
    assert turns[1] > turns[0]


def _shaking(actor: Actor, seconds: float) -> tuple[float, float]:
    """How far the wrists go up and down within a few frames, not counting where they are on their way to."""
    turns = [(pose.arm_l.wrist, pose.arm_r.wrist) for pose, _face in _run(actor, seconds)]
    left, right = (
        [b - (a + c) / 2 for a, b, c in zip(side, side[6:], side[12:], strict=False)]
        for side in zip(*turns, strict=True)
    )
    return max(map(abs, left)), max(map(abs, right))


def _excited(mood: Mood, monkeypatch: pytest.MonkeyPatch) -> Actor:
    """It speaks in a mood, with both paws in the air and no word stronger than the others."""
    airborne = {"way_l": 3.0, "way_r": 3.0}
    monkeypatch.setitem(acting._GESTURES, mood, ({}, airborne, airborne))
    actor = Actor(act="speaking")
    actor.mood = mood
    actor._gesture, actor._next_gesture = 1, 99.0
    actor.level, actor.mouth = 0.12, LOUD
    return actor


def test_paws_in_the_air_shake_out_of_surprise_and_hold_on_again(monkeypatch: pytest.MonkeyPatch) -> None:
    actor = _excited("surprised", monkeypatch)
    _after(actor, 0.55)
    assert min(_shaking(actor, 0.6)) > 0.08
    _after(actor, 1.0)
    assert max(_shaking(actor, 0.6)) < 0.05


def test_paws_in_the_air_shake_one_after_the_other_out_of_joy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(acting._Drift, "__call__", lambda _self, _t: 0.5)
    actor = _excited("happy", monkeypatch)
    _after(actor, 0.6)
    turns = [pose for pose, _face in _run(actor, 1.0)]
    left, right = ([getattr(pose, arm).wrist for pose in turns] for arm in ("arm_l", "arm_r"))
    left, right = ([value - sum(side) / len(side) for value in side] for side in (left, right))
    assert max(left) - min(left) > 0.12 and max(right) - min(right) > 0.12
    assert sum(a * b for a, b in zip(left, right, strict=True)) < 0


@pytest.mark.parametrize("mood", ["", "curious", "sorry", "calm"])
def test_nobody_else_shakes_its_paws(mood: Mood, monkeypatch: pytest.MonkeyPatch) -> None:
    actor = _excited(mood, monkeypatch)
    _after(actor, 0.55)
    assert max(_shaking(actor, 0.8)) < 0.05


def test_an_excited_paw_does_not_jump_when_the_mood_is_over(monkeypatch: pytest.MonkeyPatch) -> None:
    actor = _excited("surprised", monkeypatch)
    monkeypatch.setitem(acting._GESTURES, "", acting._GESTURES["surprised"])
    for frames in range(40, 56):  # wherever it is in its swing
        before = _after(actor, frames * FRAME_S)[0].arm_l.wrist
        actor.mood = ""
        assert abs(actor.step(FRAME_S)[0].arm_l.wrist - before) < 0.12, frames
        actor = _excited("surprised", monkeypatch)


# --- what it feels ----------------------------------------------------------------------------------


def test_listening_pricks_the_ears_up_and_a_louder_person_more_so() -> None:
    quiet, loud = Actor(act="listening"), Actor(act="listening")
    loud.level = 1.0
    ears = [_after(actor, 2)[0].ear_l for actor in (quiet, loud)]
    assert 0.6 < ears[0] < ears[1]


def test_being_sorry_is_in_the_brows_and_not_in_a_smile() -> None:
    sorry, idle = _after(Actor(act="sorry"), 2)[1], _after(Actor(), 2)[1]
    assert sorry.plead > 0.8 > 0.5 > idle.plead
    assert sorry.pupil > idle.pupil
    assert sorry.smile < 0 < idle.smile


def _spoken(mood: Mood) -> tuple[Pose, Face]:
    """The middle of what is seen in the second second of a sentence."""
    actor = Actor(seed=9, act="speaking")
    actor.mood = mood
    frames = list(_talk(actor, 1.6))[60:]
    pose, face = Pose(), Face()
    for name in ("ear_l", "ear_r", "head_roll", "head_pitch"):
        setattr(pose, name, sorted(getattr(pose, name) for pose, _face in frames)[len(frames) // 2])
    for name in ("smile", "brow_l", "brow_r", "plead", "cheeks", "pupil", "upper_l", "lower_l"):
        setattr(face, name, sorted(getattr(face, name) for _pose, face in frames)[len(frames) // 2])
    return pose, face


def test_no_two_moods_look_the_same() -> None:
    looks: dict[Mood, list[float]] = {}
    for mood in get_args(Mood):
        pose, face = _spoken(mood)
        looks[mood] = [
            *(pose.ear_l, pose.ear_r, 4 * pose.head_roll, 4 * pose.head_pitch),
            *(face.smile, face.brow_l, face.brow_r, face.plead, 2 * face.upper_l, 2 * face.lower_l),
        ]
    for a in looks:
        for b in looks:
            if a < b:
                assert math.dist(looks[a], looks[b]) > 0.35, (a, b)


def test_a_mood_is_what_it_is_called() -> None:
    plain, sorry, happy, curious = _spoken(""), _spoken("sorry"), _spoken("happy"), _spoken("curious")
    assert sorry[1].smile < -1 and sorry[1].plead > 0.8 and sorry[0].ear_l < -0.2
    assert happy[1].smile > plain[1].smile + 0.3 and happy[1].lower_l > plain[1].lower_l + 0.1
    assert curious[1].brow_l > curious[1].brow_r + 0.5 and curious[0].head_roll > plain[0].head_roll + 0.05


def test_who_is_sorry_hardly_dares_to_open_its_mouth_and_its_corners_stay_down() -> None:
    faces = []
    moods: tuple[Mood, ...] = ("", "sorry")
    for mood in moods:
        actor = Actor(seed=9, act="speaking")
        actor.mood = mood
        actor.level, actor.mouth = 0.5, (0.6, 0.5, 0.0, 0.0, 0.0, 0.0)
        faces.append(_after(actor, 1.0)[1])
    plain, sorry = faces
    assert sorry.open < 0.75 * plain.open and sorry.wide < plain.wide - 0.05
    assert sorry.smile < -1.2 and sorry.swell > 0.3


def test_a_small_mouth_does_not_grin_at_every_ee_nor_lift_the_cheeks_as_much() -> None:
    faces: dict[Mood, tuple[Face, Face]] = {}
    moods: tuple[Mood, ...] = ("", "sorry", "surprised")
    for mood in moods:
        actor = Actor(seed=9, act="speaking")
        actor.mood = mood
        rests = _after(actor, 1.8)[1]
        actor.level, actor.mouth = 0.4, (0.3, 1.0, 0.0, 0.0, 0.0, 0.0)
        faces[mood] = rests, _after(actor, 0.5)[1]
    _, plain = faces[""]
    for mood in moods[1:]:
        rests, says = faces[mood]
        assert rests.wide + 0.08 < says.wide < plain.wide - 0.08, mood
        assert says.cheeks < 0.75 * plain.cheeks, mood


def test_a_surprise_ducks_and_then_flies_up() -> None:
    actor = Actor(act="speaking")
    _after(actor, 1.0)
    before = actor.step(FRAME_S)[0]
    actor.mood = "surprised"
    frames = list(_run(actor, 0.4))
    ducks, flies = frames[:5], frames[5:]
    assert any(_shut(face) for _pose, face in ducks) and min(pose.squash for pose, _face in ducks) < -0.01
    assert max(pose.y for pose, _face in ducks) < 0.02 < 0.03 < max(pose.y for pose, _face in flies)
    assert min(pose.head_pitch for pose, _face in flies) < max(pose.head_pitch for pose, _face in ducks) - 0.02
    assert min(pose.chest_pitch for pose, _face in flies) < before.chest_pitch - 0.1
    assert frames[-1][1].swell > 0.5 and frames[-1][1].brow_l > 1.2


def test_a_fright_takes_its_breath_away_for_a_while() -> None:
    def breaths(mood: Mood, after: float) -> int:
        actor = Actor(act="speaking")
        actor.mood = mood
        _after(actor, after)
        air = [pose.breath for pose, _face in _run(actor, 3.0)]
        return sum((b - a) * (c - b) < 0 for a, b, c in zip(air, air[1:], air[2:], strict=False))

    assert breaths("surprised", 0.6) >= breaths("", 0.6) + 3
    assert breaths("surprised", 6.0) <= breaths("", 6.0) + 1


def test_a_surprise_throws_one_paw_up_and_lays_the_other_on_its_heart() -> None:
    for seed in range(6):
        actor = Actor(seed=seed, act="speaking")
        actor.mood = "surprised"
        pose, _face = _after(actor, 0.8)
        assert abs(pose.arm_r.way - 5.0) < 0.25 and abs(pose.arm_l.way - 3.0) < 0.25, seed


def test_out_of_joy_it_squeezes_its_eyes_on_a_strong_word() -> None:
    def narrow(mood: Mood) -> float:
        actor = Actor(seed=4, act="speaking")
        actor.mood = mood
        _after(actor, 1.0)
        before = actor.step(FRAME_S)[1]
        actor.level, actor.mouth = 0.9, LOUD
        faces = [face for _pose, face in _run(actor, 0.35)]
        return before.upper_l - before.lower_l - min(face.upper_l - face.lower_l for face in faces)

    assert narrow("happy") > narrow("proud") + 0.08


def test_a_surprise_keeps_its_eyes_wide_through_the_words() -> None:
    for seed in range(5):
        blinks = next(i for i, step in enumerate(_run(Actor(seed=seed, act="speaking"), 20.0)) if _shut(step[1]))
        actor = Actor(seed=seed, act="speaking")
        _after(actor, blinks * FRAME_S - 0.8)  # it was about to blink
        actor.mood = "surprised"
        _after(actor, 0.4)
        assert min(face.upper_l - face.lower_l for _pose, face in _run(actor, 1.1)) > 1.6, seed


def test_nobody_stays_surprised() -> None:
    actor = Actor(act="speaking")
    actor.mood = "surprised"
    start = max(face.brow_l for _pose, face in _run(actor, 0.5))
    later = [face.brow_l for _pose, face in _run(actor, 8.0)][-120:]
    assert start > 0.8 > 0.6 > sorted(later)[60]


@pytest.mark.parametrize("act", ["speaking", "listening", "idle"])
def test_a_surprise_leaves_the_mouth_open_for_a_moment_just_as_it_was_photographed(act: Act) -> None:
    actor = Actor(act=act)
    actor.mood = "surprised"
    face = _after(actor, 0.7)[1]
    assert face.open == pytest.approx(0.62, abs=0.01) and face.wide < -0.85  # the jaw, and a round "oh"
    assert _after(actor, 1.5)[1].open == 0


def test_one_mood_right_after_the_other_does_not_throw_it_over() -> None:
    actor = Actor(act="speaking")
    moods: tuple[Mood, ...] = ("surprised", "sorry")
    for mood in moods * 60:
        actor.mood = mood
        _assert_within_limits(*actor.step(FRAME_S))


def test_a_surprise_is_no_joy() -> None:
    moods: tuple[Mood, ...] = ("surprised", "happy")
    actors = Actor(seed=3, act="speaking"), Actor(seed=3, act="speaking")
    for actor, mood in zip(actors, moods, strict=True):
        actor.mood = mood
    (drawn_back, amazed), (_leaning, glad) = (_after(actor, 0.7) for actor in actors)
    assert amazed.smile < -0.1 < 0.3 < glad.smile
    assert amazed.upper_l > glad.upper_l + 0.1 and abs(amazed.pupil - glad.pupil) < 0.15  # the same eyes
    assert amazed.upper_l - amazed.lower_l > glad.upper_l - glad.lower_l + 0.25
    assert amazed.swell > 0.5 > 0.1 > glad.swell
    assert drawn_back.chest_pitch < -0.06 and drawn_back.arm_l.way > 2.5  # with a paw on its heart


def test_the_words_of_a_surprise_get_the_mouth() -> None:
    gasping, saying = Actor(act="speaking"), Actor(act="speaking")
    for actor in (gasping, saying):
        actor.mood = "surprised"
        _after(actor, 0.3)
    saying.level, saying.mouth = 0.5, (0.2, 1.0, 0.0, 0.0, 0.0, 0.0)
    gasps, says = _after(gasping, 0.3)[1], _after(saying, 0.3)[1]
    assert says.open < 0.3 < 0.6 < gasps.open
    assert gasps.wide < -0.8 and says.wide > gasps.wide + 0.08  # an "oh", and then the shape of what it says


def test_nobody_smiles_before_they_know_what_surprised_them() -> None:
    actor = Actor(act="speaking")
    actor.mood = "surprised"
    _after(actor, 0.3)
    assert max(face.smile for _pose, face in _run(actor, 1.0)) < -0.5


def test_a_pause_between_the_words_of_a_surprise_is_no_new_one() -> None:
    actor = Actor(act="speaking")
    actor.mood = "surprised"
    actor.level, actor.mouth = 0.5, (0.6, 0.8, 0.0, 0.0, 0.0, 0.0)
    _after(actor, 0.4)
    actor.level, actor.mouth = 0.0, SHUT
    opens = [face.open for _pose, face in _run(actor, 0.4)]
    assert max(b - a for a, b in itertools.pairwise(opens)) < 0.02 and opens[-1] < 0.05  # it only closes


def test_who_listens_leans_in() -> None:
    for seed in range(4):
        listening, idle = Actor(seed=seed, act="listening"), Actor(seed=seed)
        assert _after(listening, 2.0)[0].chest_pitch > _after(idle, 2.0)[0].chest_pitch + 0.08


def test_a_mood_goes_on_when_the_words_are_over_but_not_in_its_sleep() -> None:
    happy, plain = Actor(seed=4), Actor(seed=4)
    happy.mood = "happy"
    assert _after(happy, 1.5)[1].smile > _after(plain, 1.5)[1].smile + 0.15
    happy, plain = Actor(seed=4, act="sleeping"), Actor(seed=4, act="sleeping")
    happy.mood = "happy"
    assert _after(happy, 3)[1].smile == pytest.approx(_after(plain, 3)[1].smile, abs=0.05)


# --- its paws ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("mood", get_args(Mood))
def test_the_paws_tell_something_now_and_then_and_rest_in_between(mood: Mood) -> None:
    actor = Actor(seed=1, act="speaking")
    actor.mood = mood
    away = [max(abs(pose.arm_l.way), abs(pose.arm_r.way)) > 0.7 for pose, _face in _talk(actor, 40)]
    assert 0.25 < sum(away) / len(away) < 0.85


def test_who_thinks_taps_its_chin() -> None:
    actor = Actor(seed=1, act="thinking")
    wrists = [pose.arm_l.wrist for pose, _face in _run(actor, 12) if pose.arm_l.way > 4.8]
    assert len(wrists) > 60 and min(wrists) < -0.12


def test_a_wave_dips_goes_up_swings_three_times_and_comes_down_again() -> None:
    actor = Actor()
    actor.play("wave")
    poses = [pose for pose, _face in _run(actor, 3.4)]
    ways = [pose.arm_r.way for pose in poses]
    assert min(ways[:12]) < -0.05  # it gathers way first
    top = ways[30:120]
    turns = [i for i in range(1, len(top) - 1) if top[i - 1] < top[i] >= top[i + 1] and top[i] > 6.8]
    assert len(turns) == 3
    assert max(ways) < 7.2
    assert abs(ways[-1]) < 0.2
    assert all(abs(pose.arm_l.way) < 0.2 for pose in poses[60:120])  # the other paw rests


def _beside_the_head(skeleton: Skeleton, paw: tuple[float, float, float], pose: Pose) -> float:
    """How far to the right of the middle of its head its right paw is."""
    rows = skeleton.move(pose)

    def bone(name: str) -> list[list[float]]:
        first = 12 * BONES.index(name)
        return [rows[first + 4 * row : first + 4 * row + 4] for row in range(3)]

    at = [sum(a * b for a, b in zip(row, (*paw, 1.0), strict=True)) for row in bone("handR")]
    return -sum((place - row[3]) * row[0] for place, row in zip(at, bone("head"), strict=True))


@pytest.mark.parametrize("act", ["idle", "speaking", "listening"])
def test_who_waves_leans_away_from_its_paw_and_keeps_it_clear_of_the_cheek(act: Act) -> None:
    fur = load_fur()
    skeleton, arm = Skeleton(fur.joints, *fur.arms), fur.arms[1]
    for seed in range(4):
        actor = Actor(seed=seed, act=act)
        _after(actor, 0.1 + 0.5 * seed)
        actor.play("wave")
        up = [pose for pose, _face in _run(actor, 2.1)][54:]
        assert max(pose.head_roll for pose in up) < -0.05 and max(pose.chest_roll for pose in up) < 0.0, seed
        beside = [_beside_the_head(skeleton, arm.joints_at(pose.arm_r.way)[3], pose) for pose in up]
        assert min(beside) > 0.67, seed  # its cheek ends at 0.70


@pytest.mark.parametrize(("clip", "much"), [("hop", 0.62), ("wave", 0.30)])
def test_it_is_glad_with_an_open_mouth_unless_it_is_saying_something(clip: Clip, much: float) -> None:
    glad, speaks = Actor(), Actor(act="speaking")
    for actor in (glad, speaks):
        actor.play(clip)
    assert _after(glad, 0.8)[1].open == pytest.approx(much, abs=0.03)
    assert _after(speaks, 0.8)[1].open == 0
    assert _after(glad, 2.4)[1].open == 0


def test_a_hop_leaves_the_floor_with_its_eyes_shut_already() -> None:
    actor = Actor()
    _after(actor, 1.0)
    actor.play("hop")
    frames = list(_run(actor, 0.9))
    leaves = next(i for i, (pose, _face) in enumerate(frames) if pose.y > 0.02)
    assert min(pose.squash for pose, _face in frames[:leaves]) < -0.03  # it gathers itself first
    assert frames[leaves][1].upper_l - frames[leaves][1].lower_l < 0.3
    assert 0.07 < max(pose.y for pose, _face in frames) < 0.11


@pytest.mark.parametrize("mood", get_args(Mood))
def test_two_paws_that_open_are_no_mirror(mood: Mood) -> None:
    actor = Actor(seed=2, act="speaking")
    actor.mood = mood
    both = [
        (pose.arm_l.way, pose.arm_r.way)
        for pose, _face in _talk(actor, 60)
        if max(pose.arm_l.way, pose.arm_r.way) < -2.5
    ]
    assert len(both) > 30 or mood not in ("", "happy", "proud")
    assert sum(abs(a - b) < 0.5 for a, b in both) <= 0.2 * len(both)


@pytest.mark.parametrize("clip", ["hop", "wave", "yawn"])
def test_a_wave_that_is_cut_short_does_not_make_the_paw_jump(clip: Clip) -> None:
    actor = Actor()
    actor.play("wave")
    pose = next(pose for pose, _face in _run(actor, 2.0) if pose.arm_r.way > 6.8)  # near the end of a swing
    actor.play(clip)
    for _ in range(60):
        was, (pose, _face) = pose, actor.step(FRAME_S)
        assert abs(pose.arm_r.way - was.arm_r.way) < 1  # it may fall, it never skips a photograph
        assert abs(pose.arm_r.elbow - was.arm_r.elbow) < 0.1


def test_a_paw_that_is_out_at_the_side_comes_in_before_it_waves() -> None:
    actor = Actor(act="speaking")
    actor.mood = "happy"
    while _after(actor, FRAME_S)[0].arm_r.way > -3.5:
        pass
    begins = _after(actor, 0.4)[0].arm_r.way
    actor.play("wave")
    ways = [pose.arm_r.way for pose, _face in _run(actor, 3.4)]
    assert min(ways) > begins - 0.1  # its way in is the run-up already
    top = [way for way in ways if way > 5]
    turns = [i for i in range(1, len(top) - 1) if top[i - 1] < top[i] >= top[i + 1] and top[i] > 6.8]
    assert len(turns) == 3  # and no swing of it is lost on the way


def test_the_paw_that_goes_up_comes_later_than_its_arm() -> None:
    actor = Actor()
    actor.play("wave")
    rising = [pose.arm_r for pose, _face in _run(actor, 0.9) if 3 < pose.arm_r.way < 5.5]
    assert rising and min(reach.wrist for reach in rising) < -0.05


def test_the_body_gathers_itself_before_the_paw_goes_up() -> None:
    actor = Actor()
    _after(actor, 1.0)
    before = actor.step(FRAME_S)[0]
    actor.play("wave")
    poses = [pose for pose, _face in _run(actor, 0.9)]
    leans = max(range(len(poses)), key=lambda i: poses[i].chest_roll)
    rises = next(i for i, pose in enumerate(poses) if pose.arm_r.way > 1)
    assert leans < rises and poses[leans].chest_roll > before.chest_roll + 0.03
    assert min(pose.arm_r.way for pose in poses[:rises]) < -0.1  # the paw goes back before it goes up
    assert poses[-1].chest_roll < before.chest_roll - 0.02  # and the body goes with it


def test_waking_up_plays_a_clip_of_its_own() -> None:
    actor = Actor(act="sleeping")
    actor.act = "idle"
    assert actor.busy


def test_it_yawns_before_it_sleeps_but_not_when_its_eyes_were_shut_already() -> None:
    def widest(before: Act) -> float:
        actor = Actor(act=before)
        _after(actor, 1.0)
        actor.act = "sleeping"
        return max(face.open for _pose, face in _run(actor, 3.0))

    assert 0.8 < widest("idle") < 0.9  # wide, but nobody is to be frightened
    assert widest("muted") < 0.1


def test_who_starts_up_after_nodding_off_looks_lost_and_not_sly() -> None:
    actor = Actor()
    _after(actor, 1.0)
    actor.act = "sleeping"
    assert max(_run(actor, 2.5), key=lambda frame: frame[1].open)[1].plead < 0.1  # it yawns, there is nothing to beg
    starts = max((face for _pose, face in _run(actor, 0.5)), key=lambda face: face.upper_l - face.lower_l)
    assert starts.upper_l - starts.lower_l > 1.0
    assert starts.brow_l > 0.4 and starts.plead > 0.2 and starts.frown < 0.05


def test_it_nods_off_instead_of_shutting_its_eyes_once_and_for_all() -> None:
    actor = Actor()
    _after(actor, 1.0)
    actor.act = "sleeping"
    frames = list(_run(actor, 5.0))
    yawning = [i for i, (_pose, face) in enumerate(frames) if face.open > 0.8]
    assert yawning and {frames[i][1].wide for i in yawning} == {0}  # the jaw alone, all along
    after = frames[yawning[-1] :]
    nods = max(range(100), key=lambda i: after[i][0].head_pitch)
    starts = max(range(nods, len(after)), key=lambda i: after[i][1].upper_l - after[i][1].lower_l)
    assert _shut(after[nods][1]) and after[nods][0].head_pitch > 0.12
    assert not _shut(after[starts][1]) and after[starts][0].head_pitch < after[nods][0].head_pitch - 0.03
    assert all(_shut(face) for _pose, face in after[-60:]) and after[-1][0].head_pitch > 0.12


def test_it_waves_to_whoever_wakes_it_but_not_after_every_nap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(acting, "_NAP_S", 15.0)
    actor = Actor(act="sleeping")

    def waves_when_woken(act: Act, asleep: float) -> bool:
        actor.act = "sleeping"
        _after(actor, asleep)
        actor.act = act
        return any(pose.arm_r.way > 5 for pose, _face in _run(actor, 4.0))

    assert waves_when_woken("listening", 2)
    assert not waves_when_woken("listening", 2)
    assert not waves_when_woken("noting", 16)
    assert waves_when_woken("speaking", 16)


def test_a_startle_throws_the_ears_up() -> None:
    calm, startled = Actor(), Actor()
    startled.startle()
    assert _after(startled, 0.1)[0].ear_l > _after(calm, 0.1)[0].ear_l + 0.2


def test_the_tip_of_the_tail_never_whips() -> None:
    for clip in ("wave", "hop", "wake"):
        actor = Actor()
        actor.play(clip)
        lags = [pose.tail_lag for pose, _face in _run(actor, 4.0)]
        assert max(abs(lag) for lag in lags) < 0.6
        assert max(abs(b - a) for a, b in zip(lags, lags[1:], strict=False)) / FRAME_S < 3.5  # radians per second


@pytest.mark.parametrize("sweeps", [1, 2, 3, 5, 10])  # of the mouse, from side to side and back, each second
@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_a_mouse_that_runs_from_side_to_side_does_not_make_it_blink_like_mad(sweeps: int, seed: int) -> None:
    actor = _that_turns(seed=seed)
    started, cut, before = 0, 0, 9.0
    for frame in range(int(60 / FRAME_S)):
        actor.focus = (1.0 if int(frame * FRAME_S * sweeps * 2) % 2 else -1.0, 0.0)
        actor.step(FRAME_S)
        if actor._blink_t < before:
            started += 1
            cut += before < 0.215
        before = actor._blink_t
    assert started <= 30
    assert cut == 0
