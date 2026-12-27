"""The drawn fox: its file holds together, its bones move what they should, a hand can turn it, and the graphics
device gets what its shaders read."""

from __future__ import annotations

import builtins
import gc
import json
import logging
import math
import os
import re
import subprocess
import sys
import weakref
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("PySide6")
np = pytest.importorskip("numpy")

import shiboken6  # noqa: E402
from PySide6.QtCore import QByteArray  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402

import app.companion  # noqa: E402
from app.companion.ui.live.fox import brush as brush_module  # noqa: E402
from app.companion.ui.live.fox import item as item_module  # noqa: E402
from app.companion.ui.live.fox.acting import Actor, Face  # noqa: E402
from app.companion.ui.live.fox.brush import SHADERS  # noqa: E402
from app.companion.ui.live.fox.fur import (  # noqa: E402
    MUCH,
    PARTS,
    ROWS,
    THIN,
    WIDTH,
    Coat,
    Fur,
    Kept,
    Light,
    Part,
    expressions,
    framed,
    load_fur,
)
from app.companion.ui.live.fox.item import FoxItem, Wardrobe, _FoxRenderer  # noqa: E402
from app.companion.ui.live.fox.lids import EYE_ROWS, LID_ROWS, LIDS, PLACES  # noqa: E402
from app.companion.ui.live.fox.skeleton import BONES, Pose, Reach, Skeleton  # noqa: E402
from app.companion.ui.live.fox.tufts import View  # noqa: E402

IDENTITY = (1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0)
ARMS = {f"{part}{side}" for part in ("arm", "fore", "hand") for side in "LR"}
OPEN, SHUT = Face(), Face(upper_l=-0.4, upper_r=-0.4, lower_l=-0.4, lower_r=-0.4)


@pytest.fixture(scope="module")
def fur() -> Fur:
    return load_fur()


@pytest.fixture(scope="module")
def thin() -> Fur:
    return load_fur(THIN)


@pytest.fixture(scope="module")
def skeleton(fur: Fur) -> Skeleton:
    return Skeleton(fur.joints, *fur.arms)


@pytest.fixture
def coat(fur: Fur) -> Coat:
    return Coat(fur)


def _view(fur: Fur, side: int = 300) -> View:
    return framed(fur.camera, fur.photo, side, side)


def _bones(skeleton: Skeleton, pose: Pose) -> dict[str, tuple[float, ...]]:
    rows = skeleton.move(pose)
    return {name: tuple(rows[i * 12 : i * 12 + 12]) for i, name in enumerate(BONES)}


def _changed(skeleton: Skeleton, pose: Pose) -> set[str]:
    rest, moved = _bones(skeleton, Pose()), _bones(skeleton, pose)
    return {name for name in BONES if moved[name] != pytest.approx(rest[name], abs=1e-6)}


# --- its file ---------------------------------------------------------------------------------------


def test_the_runs_hold_every_tuft_one_after_the_other(fur: Fur) -> None:
    after = 0
    for run in fur.runs:
        assert run.first == after and run.count > 0
        after += run.count
    assert after == fur.count <= fur.rows * WIDTH == len(fur.places)
    assert {run.kind for run in fur.runs} == {"still", "mouth", "armL", "armR", *LIDS}


def test_every_tuft_hangs_on_bones_that_exist_with_weights_that_add_up_to_one(fur: Fur) -> None:
    assert all(0 <= bone < len(BONES) for run in fur.runs for bone in run.bones)
    assert np.abs(fur.weights.sum(1) - 1.0).max() < 1e-6


def test_what_is_behind_the_last_tuft_hangs_on_something_too(fur: Fur) -> None:
    runs = fur.tones[: fur.rows].reshape(-1, 4)[:, 3]
    assert len(runs) > fur.count and runs.max() < len(fur.runs)


def test_everything_in_the_tables_is_a_number(fur: Fur) -> None:
    assert all(np.isfinite(table).all() for table in (fur.places, fur.forms, fur.shapes))
    assert len(fur.shapes) >= 4 * fur.rows and len(fur.tones) >= 10 * fur.rows


def test_from_any_side_a_quarter_to_a_half_is_hidden_and_from_all_of_them_hardly_anything(fur: Fur) -> None:
    shown = np.zeros(128)
    for run in fur.runs:
        sides = [fur.sides.shown(run, side) for side in range(128)]
        shown += [len(tufts) for tufts in sides]
        assert len(np.unique(np.concatenate(sides))) > 0.99 * run.count, run.kind
    assert 0.5 < shown.mean() / fur.count < 0.75


@pytest.mark.parametrize(("arm", "furthest"), [(0, 5.0), (1, 7.0)])
def test_the_way_of_a_paw_goes_from_open_by_where_it_hangs_to_the_chin_or_the_wave(
    fur: Fur, arm: int, furthest: float
) -> None:
    places = fur.arms[arm].way.places
    assert list(places) == sorted(set(places)) and 0.0 in places
    assert places[0] <= -4.5 and places[-1] >= furthest


def test_a_fur_of_another_version_is_refused(tmp_path: Path) -> None:
    file = tmp_path / "fur.npz"
    np.savez(file, numbers=json.dumps({"version": 1}))
    with pytest.raises(RuntimeError, match="version 1"):
        load_fur(file)


def test_the_thin_fur_is_the_same_fox_with_fewer_tufts(fur: Fur, thin: Fur) -> None:
    assert thin.count < 0.5 * fur.count
    assert [(run.kind, run.bones) for run in thin.runs] == [(run.kind, run.bones) for run in fur.runs]
    assert (thin.camera, thin.photo, thin.joints, thin.arms) == (fur.camera, fur.photo, fur.joints, fur.arms)


# --- its bones --------------------------------------------------------------------------------------


def test_at_rest_every_bone_stays_where_it_is(skeleton: Skeleton) -> None:
    for name, bone in _bones(skeleton, Pose()).items():
        assert bone == pytest.approx(IDENTITY, abs=1e-6), name


def test_the_fur_alone_takes_an_arm_along_its_way(fur: Fur, skeleton: Skeleton) -> None:
    for way in (*fur.arms[0].way.places, -1.7, 2.4):
        bones = _bones(skeleton, Pose(arm_l=Reach(way), arm_r=Reach(way)))
        for name in ARMS:
            assert bones[name] == pytest.approx(IDENTITY, abs=1e-6), (way, name)


def test_its_shadow_stays_on_the_floor_when_it_jumps_and_draws_in(skeleton: Skeleton) -> None:
    jumps = _bones(skeleton, Pose(x=0.02, y=0.1))
    for name in set(BONES) - {"floor"}:
        assert jumps[name][7] == pytest.approx(0.1, abs=1e-6), name
    floor = jumps["floor"]
    assert floor[7] == pytest.approx(0, abs=1e-6) and floor[0] == floor[10] < 0.9


def test_it_turns_all_the_way_around_with_its_shadow(skeleton: Skeleton) -> None:
    for yaw in (0.7, math.pi / 2, math.pi, -2.0):
        for name, bone in _bones(skeleton, Pose(yaw=yaw)).items():
            assert bone[0] == pytest.approx(math.cos(yaw), abs=1e-6), name
            assert bone[2] == pytest.approx(math.sin(yaw), abs=1e-6), name


def test_a_nodding_head_takes_the_ears_but_not_the_chest(skeleton: Skeleton) -> None:
    assert _changed(skeleton, Pose(head_pitch=0.2)) == {"head", "earL", "earL2", "earR", "earR2"}


def test_a_paw_at_the_chin_goes_with_the_head_and_one_that_hangs_does_not(skeleton: Skeleton) -> None:
    rest = _bones(skeleton, Pose(arm_l=Reach(5.0)))
    nods = _bones(skeleton, Pose(arm_l=Reach(5.0), head_pitch=0.15, head_yaw=0.15))
    assert nods["handL"] != pytest.approx(rest["handL"], abs=0.01)
    assert nods["handR"] == pytest.approx(rest["handR"], abs=1e-6)


def test_a_turning_chest_takes_the_head_and_the_arms_but_not_the_tail(skeleton: Skeleton) -> None:
    changed = _changed(skeleton, Pose(chest_yaw=0.2))
    assert {"chest", "head", "earL2", *ARMS} <= changed
    assert not changed & {"root", "hips", "tail1", "tail4"}


def test_a_wag_moves_the_whole_tail_and_nothing_else(skeleton: Skeleton) -> None:
    assert _changed(skeleton, Pose(tail=0.4, tail_lag=0.4)) == {"tail1", "tail2", "tail3", "tail4"}


def test_a_breath_swells_the_chest_and_only_lifts_what_hangs_from_it(skeleton: Skeleton) -> None:
    bones = _bones(skeleton, Pose(breath=2.0))
    assert bones["chest"][0] > 1.02 and bones["chest"][10] > 1.03
    head = bones["head"]
    assert (*head[:3], *head[4:7], *head[8:11]) == pytest.approx((1, 0, 0, 0, 1, 0, 0, 0, 1), abs=1e-6)
    assert head[7] > 0.002


def test_a_wrist_that_gives_way_leaves_the_rest_of_the_arm_alone(skeleton: Skeleton) -> None:
    assert _changed(skeleton, Pose(arm_r=Reach(wrist=0.2))) == {"handR"}
    assert _changed(skeleton, Pose(arm_r=Reach(elbow=0.2))) == {"foreR", "handR"}


# --- its tufts --------------------------------------------------------------------------------------


def _part(fur: Fur, kind: str) -> Part:
    return next(part for part in fur.parts if part.run.kind == kind)


def _far(fur: Fur, view: View, yaw: float) -> dict[int, float]:
    """How far away the tufts are that only the bones move, in a fox that turned around and did nothing else."""
    turn = np.array([[math.cos(yaw), 0, math.sin(yaw)], [0, 1, 0], [-math.sin(yaw), 0, math.cos(yaw)]])
    far = (view.eye - fur.places[:, :3] @ turn.T) @ view.axes[2]
    return {i: far[i] for run in fur.runs if run.kind == "still" for i in range(run.first, run.first + run.count, 97)}


@pytest.mark.parametrize("yaw", [0.0, 1.2, math.pi])
def test_every_tuft_that_shows_is_painted_once_from_the_farthest_to_the_nearest(
    fur: Fur, coat: Coat, yaw: float
) -> None:
    view = _view(fur)
    order = coat.take(Pose(yaw=yaw), OPEN, view).order
    assert order is not None and order.max() < fur.count and len(np.unique(order)) == len(order)
    far = _far(fur, view, yaw)
    painted = [far[i] for i in order.tolist() if i in far]
    assert 0.2 * len(far) < len(painted) < 0.75 * len(far)
    assert all(after <= before + 1e-3 for before, after in zip(painted, painted[1:], strict=False))
    assert np.mean(painted) < np.mean(list(far.values())) - 0.1  # those behind the body are not among them


def test_a_head_that_turns_shows_its_other_cheek(fur: Fur, coat: Coat) -> None:
    head = next(run for run in fur.runs if run.kind == "still" and set(run.bones) == {BONES.index("head")})

    def shows(yaw: float) -> set[int]:
        order = coat.take(Pose(head_yaw=yaw), OPEN, _view(fur)).order
        assert order is not None
        return {i for i in order.tolist() if head.first <= i < head.first + head.count}

    left, right = shows(0.6), shows(-0.6)
    assert len(left - right) > 0.1 * len(left) and len(right - left) > 0.1 * len(right)


def test_who_holds_still_gives_the_graphics_card_nothing_to_do(fur: Fur, coat: Coat) -> None:
    before = coat.take(Pose(), OPEN, _view(fur))
    again = coat.take(Pose(), OPEN, _view(fur))
    assert before.order is not None and again.order is None and np.array_equal(again.bends, before.bends)


def test_a_mouth_that_opens_bends_nothing_else(fur: Fur, coat: Coat) -> None:
    rest = coat.take(Pose(), OPEN, _view(fur)).bends
    changed = rest != coat.take(Pose(), Face(open=0.5), _view(fur)).bends
    much = changed[PARTS : PARTS + MUCH].reshape(-1)
    assert {part.run.kind for part in fur.parts if much[part.much].any()} == {"mouth"}
    assert not changed[:PARTS].any() and not changed[PARTS + MUCH :].any()


def test_what_bends_slowly_is_sorted_again_after_a_few_pictures(fur: Fur, coat: Coat) -> None:
    coat.take(Pose(), OPEN, _view(fur))
    sorts = [coat.take(Pose(), Face(open=0.01 * n), _view(fur)).order is not None for n in range(1, 10)]
    assert 2 <= sum(sorts) <= 5


def test_a_paw_that_goes_up_is_higher(fur: Fur) -> None:
    bending = _part(fur, "armR").bending
    hangs, up = (bending.places(bending.much(way))[:, 1].mean() for way in (0.0, 5.0))
    assert up > hangs + 0.1


def _gap(fur: Fur, face: Face, name: str) -> float:
    """How far apart the edges of the lids are in the middle of an eye, in radii of its ball."""
    lids = fur.eyes.close(name, face, expressions(face))
    above, below = (float(np.interp(0.0, PLACES, line)) for line in (lids.upper, lids.lower))
    return above - below


@pytest.mark.parametrize("name", LIDS)
def test_the_lids_open_and_meet_and_never_pass_each_other(fur: Fur, name: str) -> None:
    assert _gap(fur, OPEN, name) > 1.0
    assert -1e-3 <= _gap(fur, SHUT, name) < 0.08
    laughs = Face(upper_l=0.28, upper_r=0.28, lower_l=0.30, lower_r=0.30)
    assert -1e-3 <= _gap(fur, laughs, name) < 0.08


def _seen_from(coat: Coat, fur: Fur, yaw: float, face: Face) -> dict[str, float]:
    """The same for both eyes of a head that is turned, as the graphics card gets it."""
    lids = coat.take(Pose(head_yaw=yaw), face, _view(fur)).bends[PARTS + MUCH :].reshape(len(LIDS), LID_ROWS, 4)
    return {name: float(lids[i, 4, 3] - lids[i, 5, 3]) for i, name in enumerate(LIDS)}


def test_the_lids_come_nearer_over_an_eye_that_is_seen_from_the_side(fur: Fur, coat: Coat) -> None:
    ahead = _seen_from(coat, fur, 0.0, OPEN)
    assert all(gap > 1.4 for gap in ahead.values())  # as far apart as the face has them
    for yaw, near, far in ((0.9, "lidL", "lidR"), (-0.9, "lidR", "lidL")):
        aside = _seen_from(coat, fur, yaw, OPEN)
        assert 0.8 < aside[near] < ahead[near] - 0.4  # half of an almond, and never a slit
        assert aside[far] > aside[near] + 0.2  # the other one still looks at whoever is there


def test_lids_that_hang_already_leave_more_than_a_line_of_an_eye_seen_from_the_side(fur: Fur, coat: Coat) -> None:
    calm = Face(upper_l=0.35, upper_r=0.35, lower_l=-0.75, lower_r=-0.75)
    for yaw, near in ((1.2, "lidL"), (-1.2, "lidR")):
        assert _seen_from(coat, fur, yaw, calm)[near] > _seen_from(coat, fur, yaw, OPEN)[near] - 0.1


@pytest.mark.parametrize("yaw", [-1.5, -0.8, 0.0, 0.8, 1.5])
def test_shut_eyes_are_shut_from_every_side(fur: Fur, coat: Coat, yaw: float) -> None:
    assert all(abs(gap) < 0.08 for gap in _seen_from(coat, fur, yaw, SHUT).values())


def test_wherever_it_looks_there_is_a_light_in_its_eyes(fur: Fur, coat: Coat) -> None:
    """Between the lids, or it would be a dead eye: that is where the shader looks for it."""
    tired = Face(upper_l=0.25, upper_r=0.25, lower_l=-0.7, lower_r=-0.7)
    for yaw in np.linspace(-1.2, 1.2, 9):
        for face in (OPEN, tired, Face(gaze_x=0.4, gaze_y=0.25), Face(gaze_x=-0.4, gaze_y=-0.35)):
            for eye in coat.take(Pose(head_yaw=float(yaw)), face, _view(fur)).eyes.reshape(len(LIDS), EYE_ROWS, 4):
                at = eye[7:10, 3]
                x, y, z = eye[7:10, :3] @ at
                assert math.hypot(x, y, z) == pytest.approx(1.0, abs=1e-3)
                upper, lower = (float(np.interp(x, PLACES, rows.ravel())) for rows in np.split(eye[11:], 2))
                assert lower < math.atan2(y, z) < upper


def _rows_of(shader: str, block: str) -> int:
    """How many times four numbers a block of the shaders has."""
    source = (SHADERS / shader).read_text(encoding="utf-8")
    found = re.search(rf"(?:uniform|struct) {block} \{{(.*?)\}}", source, re.DOTALL)
    assert found is not None
    return sum(int(count or 1) for count in re.findall(r"^\s*vec4 \w+(?:\[(\d+)\])?;", found[1], re.MULTILINE))


def test_the_blocks_of_numbers_are_as_long_as_the_shaders_read(fur: Fur, coat: Coat) -> None:
    moment = coat.take(Pose(), OPEN, _view(fur))
    assert moment.numbers.shape == (ROWS, 4) and _rows_of("fur.glsl", "Frame") == ROWS
    assert moment.eyes.shape == (brush_module._EYES_BYTES // 16, 4) == (2 * _rows_of("eyes.glsl", "Eye"), 4)
    assert moment.bends.shape == (_rows_of("settle.frag", "Bends"), 4)
    assert moment.numbers.dtype == moment.eyes.dtype == moment.bends.dtype == np.float32
    assert len(fur.runs) <= 16 and 3 * len(BONES) == 57  # what there is room for


def test_who_jumps_has_a_paler_shadow(fur: Fur, coat: Coat) -> None:
    def dark(high: float) -> float:
        return float(coat.take(Pose(y=high), OPEN, _view(fur), Light((0.1, 0.2, 0.3), 1.0)).numbers[94, 0])

    assert dark(0.0) == pytest.approx(1.0) and 0.4 < dark(0.1) < 0.7


# --- the item ---------------------------------------------------------------------------------------


@pytest.fixture
def fox(qapp: object, fur: Fur, monkeypatch: pytest.MonkeyPatch) -> FoxItem:
    monkeypatch.setattr(FoxItem, "wardrobe", SimpleNamespace(fur=fur, failed=False, tell=lambda _card: None))
    return FoxItem()


def _goes_on(fox: FoxItem, seconds: float) -> None:
    for _ in range(round(seconds * 60)):
        fox.advance(1 / 60)


def test_what_it_feels_is_told_once(fox: FoxItem) -> None:
    told: list[str] = []
    fox.mood_changed.connect(lambda: told.append(fox._get_mood()))
    for mood in ("happy", "happy", "", ""):
        fox._set_mood(mood)
    assert told == ["happy", ""]


def test_a_clock_that_goes_back_does_not_throw_the_fox_around(fox: FoxItem) -> None:
    fox.look(1.0, 0.0)
    for seconds in (0.016, -3600.0, 3600.0, 0.016):
        fox.advance(seconds)
        assert abs(fox._turn) <= 0.1


def test_there_is_nothing_to_see_before_the_fur_was_read(
    qapp: object, fur: Fur, monkeypatch: pytest.MonkeyPatch
) -> None:
    wardrobe = SimpleNamespace(fur=None, failed=False)
    monkeypatch.setattr(FoxItem, "wardrobe", wardrobe)
    fox, told = FoxItem(), list[tuple[bool, bool]]()
    fox.ready_changed.connect(lambda: told.append((fox._get_ready(), fox._get_failed())))
    _goes_on(fox, 0.1)
    assert not fox._get_ready() and not told
    wardrobe.fur = fur
    _goes_on(fox, 0.1)
    assert told == [(True, False)]


def test_who_waits_for_a_fox_that_never_comes_is_told_once(qapp: object, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(FoxItem, "wardrobe", SimpleNamespace(fur=None, failed=True))
    fox, told = FoxItem(), list[tuple[bool, bool]]()
    fox.ready_changed.connect(lambda: told.append((fox._get_ready(), fox._get_failed())))
    _goes_on(fox, 0.1)
    assert told == [(False, True)]


@pytest.mark.parametrize("wrong", [OSError("no such file"), zipfile.BadZipFile("half a file"), EOFError("nothing")])
def test_a_fur_that_cannot_be_read_is_noted_and_the_window_goes_on(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, wrong: Exception
) -> None:
    def refuses(_card: bool) -> Fur:
        raise wrong

    monkeypatch.setattr(item_module, "_read", refuses)
    wardrobe = Wardrobe()
    wardrobe.tell(True)
    with caplog.at_level(logging.ERROR):
        wardrobe.run()
    assert wardrobe.fur is None and wardrobe.failed and "there is no fox to show" in caplog.text


@pytest.mark.parametrize("was", [None, "3"])
def test_only_the_sums_of_the_fur_are_told_to_use_one_thread(monkeypatch: pytest.MonkeyPatch, was: str | None) -> None:
    name = "OPENBLAS_NUM_THREADS"
    if was is None:
        monkeypatch.delenv(name, raising=False)
    else:
        monkeypatch.setenv(name, was)
    told, really = list[str | None](), builtins.__import__

    def imports(module: str, *rest: Any, **more: Any) -> Any:  # noqa: ANN401 - whatever Python hands on
        if module == "numpy":
            told.append(os.environ.get(name))
        return really(module, *rest, **more)

    monkeypatch.setattr(builtins, "__import__", imports)
    item_module._bring_numpy()
    assert told[0] == "1" and os.environ.get(name) == was  # that is when numpy looks


def test_where_the_processor_draws_it_gets_the_thin_fur_and_keeps_it(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = list[bool]()
    monkeypatch.setattr(item_module, "_read", asked.append)
    wardrobe = Wardrobe()
    wardrobe.start()
    wardrobe.join(0.2)
    assert wardrobe.is_alive() and not asked  # it waits until that is known
    for card in (False, True):
        wardrobe.tell(card)
    wardrobe.join(5)
    assert asked == [False]


def test_a_hand_turns_it_around_and_let_go_it_faces_the_person_again(fox: FoxItem) -> None:
    for _ in range(12):
        fox.spin(0.05)
        fox.advance(1 / 60)
    assert fox.pose.yaw == pytest.approx(12 * 0.05 * 3.4)
    before = fox.pose.yaw
    fox.letGo()
    _goes_on(fox, 0.2)
    assert fox.pose.yaw > before + 0.3  # it goes on for a while
    _goes_on(fox, 12)
    assert fox.pose.yaw == 0.0


def test_a_hand_that_holds_it_keeps_it_there(fox: FoxItem) -> None:
    fox.spin(0.4)
    _goes_on(fox, 5)
    assert fox.pose.yaw == pytest.approx(0.4 * 3.4)


def test_the_way_back_is_the_shorter_one(fox: FoxItem) -> None:
    fox.spin(1.5)  # nearly once around
    _goes_on(fox, 1)
    fox.letGo()
    _goes_on(fox, 12)
    assert fox.pose.yaw == 0.0
    assert fox._spin == 0.0


def test_who_is_turned_keeps_looking_at_the_person_as_long_as_its_neck_allows(fox: FoxItem) -> None:
    fox.spin(0.15)
    _goes_on(fox, 0.5)
    assert fox.pose.yaw + fox.pose.head_yaw == pytest.approx(0.0, abs=0.2)
    fox.spin(0.75)  # now it shows its back
    _goes_on(fox, 0.5)
    assert abs(fox.pose.head_yaw) < 0.3


def test_only_qt_deletes_the_half_that_draws(fox: FoxItem) -> None:
    """PySide believes that it is Python's: deleted by both, the whole app ended with its window."""
    half = weakref.ref(fox.createRenderer())
    fox.forget_graphics()
    shiboken6.delete(fox)
    gc.collect()
    kept = half()
    assert kept is not None and shiboken6.isValid(kept)
    shiboken6.delete(kept)  # as Qt does, with its scene
    del kept
    shiboken6.delete(FoxItem().createRenderer())
    assert half() is None


# --- the graphics device ----------------------------------------------------------------------------


@pytest.mark.parametrize("accepts", [0, 4, 6], ids=["a sampler", "a buffer", "a texture"])
def test_a_device_that_refuses_the_fox_is_noted_and_left_clean(
    fox: FoxItem, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, accepts: int
) -> None:
    class Resource:
        gone = False

        def __init__(self, accepted: bool) -> None:
            self.accepted = accepted

        def create(self) -> bool:
            return self.accepted

        def destroy(self) -> None:
            self.gone = True

    class Batch:
        given_back = 0

        def upload(self, *_what: object) -> None: ...

        uploadTexture = generateMips = upload  # noqa: N815 (Qt)

        def release(self) -> None:
            self.given_back += 1

    made, batches = list[Resource](), list[Batch]()

    class Device:
        def isTextureFormatSupported(self, *_what: object) -> bool:  # noqa: N802 (Qt)
            return True

        def newBuffer(self, *_what: object) -> Resource:  # noqa: N802 (Qt)
            made.append(Resource(accepted=len(made) < accepts))
            return made[-1]

        newSampler = newTexture = newBuffer  # noqa: N815 (Qt)

        def driverInfo(self) -> SimpleNamespace:  # noqa: N802 (Qt)
            return SimpleNamespace(deviceType=None, deviceName=QByteArray())

        def nextResourceUpdateBatch(self) -> Batch:  # noqa: N802 (Qt)
            batches.append(Batch())
            return batches[-1]

    renderer = _FoxRenderer()
    monkeypatch.setattr(renderer, "rhi", Device)
    with caplog.at_level(logging.ERROR):
        for _picture in range(3):
            renderer.synchronize(fox)
    renderer.release()  # and the window closes
    assert caplog.text.count("the fox cannot be drawn") == 1
    assert [resource.gone for resource in made] == [True] * accepts + [False]
    assert [batch.given_back for batch in batches] == [1]
    assert renderer._brush is None and renderer._coat is None


@pytest.fixture(scope="module", params=["d3d11", "opengl"])
def pictures(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> dict[str, QImage]:
    """As Windows draws it and as Linux does, both times without a graphics card."""
    if sys.platform != "win32":
        pytest.skip("it takes the graphics devices of Windows")
    folder = tmp_path_factory.mktemp("fox")
    environment = {
        **os.environ,
        "PYTHONPATH": str(Path(app.companion.__file__).parents[2]),
        "QSG_RHI_BACKEND": request.param,
        # The OpenGL that comes with Qt is an old one: it can do all of this, and says it cannot.
        "QT_OPENGL": "software",
        "MESA_GL_VERSION_OVERRIDE": "3.3",
        "MESA_GLSL_VERSION_OVERRIDE": "330",
    }
    done = subprocess.run(
        [sys.executable, str(Path(__file__).with_name("draw_fox.py")), str(folder)],
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if done.returncode == 77:
        pytest.skip(f"there is no {request.param} here")
    assert done.returncode == 0, done.stderr
    return {file.stem: QImage(str(file)) for file in folder.glob("*.png")}


def _covered(image: QImage) -> float:
    many = image.width() * image.height()
    return sum(image.pixelColor(n % image.width(), n // image.width()).alpha() > 200 for n in range(many)) / many


def test_there_is_a_fox_in_the_middle_and_nothing_in_the_corners(pictures: dict[str, QImage]) -> None:
    image = pictures["front"]
    assert [image.pixelColor(x, y).alpha() for x in (1, 158) for y in (1, 80)] == [0, 0, 0, 0]
    assert 0.2 < _covered(image) < 0.6


def test_it_is_as_large_from_behind(pictures: dict[str, QImage]) -> None:
    assert _covered(pictures["back"]) == pytest.approx(_covered(pictures["front"]), rel=0.25)


def test_its_shadow_lies_on_the_floor(pictures: dict[str, QImage]) -> None:
    """Black, and the floor shows through."""
    image = pictures["front"]
    points = [image.pixelColor(x, y) for x in range(image.width()) for y in range(120, image.height())]
    assert sum(8 < point.alpha() < 160 and point.value() < 8 for point in points) > 100


def test_closed_lids_hide_the_dark_eyes(pictures: dict[str, QImage]) -> None:
    def dark(image: QImage) -> int:
        """How many points between the ears and the nose are dark."""
        return sum(image.pixelColor(x, y).value() < 60 for x in range(50, 100) for y in range(40, 60))

    # Open, they are two dark discs; shut, hardly more than a point of the line of the lashes is as dark.
    assert dark(pictures["asleep"]) < 6 < 15 < dark(pictures["front"])


def test_a_mouth_is_painted_with_nothing_of_the_one_before(pictures: dict[str, QImage]) -> None:
    """OpenGL did: two of its painters shared their bindings, and the second one never got the numbers of the moment."""

    def channels(image: QImage) -> list[int]:
        colours = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
        return [part for colour in colours for part in (colour.red(), colour.green(), colour.blue(), colour.alpha())]

    after, alone = channels(pictures["aside"]), channels(pictures["alone"])
    assert max(abs(a - b) for a, b in zip(after, alone, strict=True)) <= 3


def test_an_open_mouth_is_dark_and_has_something_in_it(pictures: dict[str, QImage]) -> None:
    def dark(image: QImage) -> int:
        """How many points under the nose are dark, and not by a hair."""
        return sum(image.pixelColor(x, y).value() < 70 for x in range(66, 94) for y in range(66, 84))

    assert dark(pictures["speaking"]) > dark(pictures["front"]) + 20


def test_a_minute_of_acting_can_be_drawn(fur: Fur, coat: Coat) -> None:
    actor, view = Actor(seed=4), _view(fur)
    actor.act = "speaking"
    for n in range(240):
        actor.mouth, actor.level = (0.5 + 0.5 * math.sin(n), math.cos(n), 0.0, 0.0, 0.0, 0.0), 0.5
        moment = coat.take(*actor.step(0.25), view)
        assert all(np.isfinite(numbers).all() for numbers in (moment.numbers, moment.eyes, moment.bends))


def test_what_is_kept_of_each_side_changes_nothing_that_is_painted(fur: Fur) -> None:
    """Turned around twice, so that the second time all of it is taken from what was kept the first one."""
    kept, plain, actor = Coat(fur), Coat(fur), Actor(seed=1)
    view = _view(fur)
    room = fur.kept.room
    for number in range(48):
        pose, face = actor.step(1 / 60)
        pose.yaw = math.tau * number / 24
        fur.kept.room = room
        one = kept.take(pose, face, view)
        fur.kept.room = 0  # nothing stays for the next one
        other = plain.take(pose, face, view)
        assert (one.order is None) == (other.order is None)
        if one.order is not None:
            assert (one.order == other.order).all()
        fur.kept.room = room


def test_what_is_kept_has_a_limit(fur: Fur) -> None:
    kept = Kept(1_000)
    run = fur.runs[0]
    for side in range(20):
        kept.put(run, side, np.arange(10), np.zeros((10, 4), np.float32))
    assert 0 < kept.used <= 1_000
    assert kept.get(run, 19) is not None and kept.get(run, 0) is None
