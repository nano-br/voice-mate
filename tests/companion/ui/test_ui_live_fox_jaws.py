"""The mouth of the drawn fox: one straight jaw under soft lips, an inside that is only there while it is open, and lids
whose corners stay where they are."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("PySide6")
np = pytest.importorskip("numpy")

from numpy.typing import NDArray  # noqa: E402

from app.companion.ui.live.fox import brush as brush_module  # noqa: E402
from app.companion.ui.live.fox.acting import Face  # noqa: E402
from app.companion.ui.live.fox.fur import FILE, THIN, Coat, Fur, expressions, framed, load_fur  # noqa: E402
from app.companion.ui.live.fox.jaws import CORNER, JAWS, MOUTH_ROWS, square_of  # noqa: E402
from app.companion.ui.live.fox.lids import LIDS, PLACES  # noqa: E402
from app.companion.ui.live.fox.skeleton import BONES, Pose, Skeleton  # noqa: E402
from app.companion.ui.live.fox.tufts import View  # noqa: E402

ROUND = Face(open=0.6, wide=-0.88)


@pytest.fixture(scope="module")
def fur() -> Fur:
    return load_fur()


@pytest.fixture(scope="module")
def mouth_file() -> dict[str, Any]:
    with np.load(FILE.with_name(JAWS)) as data:
        return {name: data[name] for name in ("lips", "opens", "old")}


def _head(fur: Fur, pose: Pose) -> NDArray[Any]:
    rows = Skeleton(fur.joints, *fur.arms).move(pose)
    head: NDArray[Any] = np.asarray(rows, np.float32).reshape(len(BONES), 3, 4)[BONES.index("head")]
    return head


def _view(fur: Fur) -> View:
    return framed(fur.camera, fur.photo, 300, 300)


# --- its jaw ----------------------------------------------------------------------------------------


def test_the_lower_lip_seen_from_the_side_is_straight_in_every_shape_of_the_mouth(mouth_file: dict[str, Any]) -> None:
    """The underside of the mouth never curves, not even for an "o": from where the corner ends in its point to near the
    front, the height of the edge goes with how far ahead it is along one straight line, on either side.

    The two narrowest openings of the table are left out: there the lips still lie on one another.
    """
    lips = mouth_file["lips"][:, :, 1, 0]  # of every opening and width, the edge of the lower one
    open_enough = mouth_file["opens"] >= 0.05
    assert lips.shape[2] == 49 and open_enough.sum() >= 6
    worst = 0.0
    for shape in lips[open_enough].reshape(-1, 49, 3):
        for side in (shape, shape[::-1]):
            high, ahead = side[4:23, 1], side[4:23, 2]
            line = np.polyval(np.polyfit(ahead, high, 1), ahead)
            worst = max(worst, float(np.abs(line - high).max() / math.hypot(np.ptp(ahead), np.ptp(high))))
    assert worst < 0.015


def test_no_small_expression_stretches_the_fur_that_goes_down_with_the_jaw(
    fur: Fur, mouth_file: dict[str, Any]
) -> None:
    """Only the fur of the lips themselves goes along with what a smile or a word does to their skin."""
    part = next(part for part in fur.parts if part.run.kind == "mouth")
    shut, opened = (part.bending.places(part.bending.much(how, 0.0)) for how in (0.0, 0.6))
    with np.load(FILE) as data:
        old, stirs = data["old"][part.run.tufts].astype(np.float32), data["stirs"][part.run.tufts]
    lips = mouth_file["old"].reshape(-1, 3).astype(np.float32)  # where they were on the face the expressions know
    from_lips = np.min([np.linalg.norm(old[:, :2] - lip[:2], axis=1) for lip in lips], axis=0)
    jaw = (shut[:, 1] - opened[:, 1] > 0.03) & (np.abs(old[:, 0]) < 0.12) & (from_lips > 0.03)
    assert jaw.sum() > 500
    assert np.count_nonzero(stirs[jaw]) <= 0.02 * jaw.sum()


@pytest.mark.parametrize("file", [FILE, THIN], ids=["whole", "thin"])
@pytest.mark.parametrize("wide", [-0.7, 0.0, 0.7])
@pytest.mark.parametrize("much", [0.15, 0.3, 0.6, 1.0])
def test_under_the_open_jaw_there_is_one_even_line_and_nothing_hangs_from_it(
    file: Path, much: float, wide: float
) -> None:
    """Its fur is short: no hair that was not there while the mouth was shut comes out under it when it opens."""
    fur = load_fur(file)
    part = next(part for part in fur.parts if part.run.kind == "mouth")
    how = part.bending.much(much, wide)
    with np.load(file) as data:
        shows = data["mouth/mean"][:, 7] + np.tensordot(how, data["mouth/forms"][:, :, 7].astype(np.float32), 1)
        solid = data["colour"][part.run.tufts][:, 3]
    tilt, (up, ahead) = fur.jaws._tilt, fur.jaws._hinge[1:]
    places = (part.bending.places(how)[:, :3] - tilt[:3, 3]) @ tilt[:3, :3]  # in a head that looks ahead
    places[:, 1:] -= up, ahead
    angle = fur.jaws.turn * much  # and back to where the jaw is while the mouth is shut
    high = places[:, 1] * math.cos(angle) + places[:, 2] * math.sin(angle) + up
    far = places[:, 2] * math.cos(angle) - places[:, 1] * math.sin(angle) + ahead
    seen = (shows > 0.4) & (solid > 0.3) & (np.abs(places[:, 0]) < 0.12) & (high < 1.02)
    starts = np.arange(0.30, 0.495, 0.02)
    edge = np.array([high[seen & (far >= start) & (far < start + 0.02)].min() for start in starts])
    assert np.diff(edge).max() < 0.005  # towards the throat it only goes up
    assert np.abs(np.polyval(np.polyfit(starts, edge, 2), starts) - edge).max() < 0.007


# --- its inside -------------------------------------------------------------------------------------


def test_a_shut_mouth_has_no_inside_and_an_open_one_has_one_made_of_numbers(fur: Fur) -> None:
    view, bone = _view(fur), _head(fur, Pose())
    side = square_of(view)
    assert side > 0 and side % 32 == 0
    assert fur.jaws.take(Face(), bone, view, side) is None
    inside = fur.jaws.take(Face(open=0.6), bone, view, side)
    assert inside is not None
    assert inside.corners.shape == (fur.jaws.soft, CORNER) and np.isfinite(inside.corners).all()
    assert inside.numbers.shape == (MOUTH_ROWS, 4) and np.isfinite(inside.numbers).all()


def test_from_the_side_a_round_mouth_is_an_open_one_like_any_other(fur: Fur) -> None:
    view = _view(fur)
    assert fur.jaws.seen(ROUND, _head(fur, Pose()), view).wide == pytest.approx(ROUND.wide)
    for yaw in (-1.4, 1.4):
        seen = fur.jaws.seen(ROUND, _head(fur, Pose(yaw=yaw)), view)
        assert seen.wide >= -1e-6 and seen.open == ROUND.open
    broad = Face(open=0.6, wide=0.3)
    assert fur.jaws.seen(broad, _head(fur, Pose(yaw=1.4)), view) == broad


def test_only_from_the_side_something_shows_through_behind_the_mouth(fur: Fur) -> None:
    view = _view(fur)
    front, side = (fur.jaws.take(Face(open=0.6), _head(fur, Pose(yaw=yaw)), view, square_of(view)) for yaw in (0, 1.4))
    assert front is not None and side is not None
    assert front.beyond is None and side.beyond is not None and side.beyond > 0


def test_what_is_behind_the_mouth_is_what_is_farthest_away(fur: Fur) -> None:
    coat, view = Coat(fur), _view(fur)
    front = coat.take(Pose(), Face(open=0.6), view)
    assert front.order is not None and front.beyond == 0
    side = coat.take(Pose(yaw=1.4), Face(open=0.6), view)
    assert side.order is not None and 0 < side.beyond < len(side.order)
    ear = next(run for run in fur.runs if run.kind == "still" and BONES[run.bones[0]] == "earL")
    behind = side.order[: side.beyond]
    assert np.count_nonzero((behind >= ear.first) & (behind < ear.first + ear.count)) > 0


def test_in_a_round_mouth_the_lower_lip_covers_the_teeth(fur: Fur) -> None:
    view, bone = _view(fur), _head(fur, Pose())
    sinks = []
    for wide in (0.4, 0.0, -0.5, -1.0):
        inside = fur.jaws.take(Face(open=0.6, wide=wide), bone, view, square_of(view))
        assert inside is not None
        sinks.append(float(inside.numbers[1, 3]))
    assert sinks[0] == sinks[1] == 0.0 < sinks[2] < sinks[3] < 0.05


# --- its lids ---------------------------------------------------------------------------------------


def _edges(fur: Fur, face: Face, name: str) -> tuple[NDArray[Any], NDArray[Any]]:
    lids = fur.eyes.close(name, face, expressions(face))
    return lids.upper, lids.lower


@pytest.mark.parametrize("name", LIDS)
def test_the_corners_of_an_eye_stay_where_they_are_whatever_the_cheeks_do(fur: Fur, name: str) -> None:
    for upper, lower in ((1.06, -0.90), (0.0, -0.70)):
        still = Face(upper_l=upper, upper_r=upper, lower_l=lower, lower_r=lower)
        raised = Face(upper_l=upper, upper_r=upper, lower_l=lower, lower_r=lower, cheeks=1.2, smile=1.0)
        for before, after in zip(_edges(fur, still, name), _edges(fur, raised, name), strict=True):
            assert after[[0, -1]] == pytest.approx(before[[0, -1]], abs=0.02)


@pytest.mark.parametrize("name", LIDS)
def test_the_edge_of_a_lid_that_is_halfway_shut_is_level(fur: Fur, name: str) -> None:
    halfway = Face(upper_l=0.0, upper_r=0.0, lower_l=-0.9, lower_r=-0.9)
    upper, _lower = _edges(fur, halfway, name)
    height = np.sin(upper) * np.sqrt(1.0 - PLACES**2)  # on the ball of the eye
    lid = fur.eyes.lids[name]
    # The ball sits askew, its outer corner higher: level in the face is an edge that goes down so much as it goes out.
    out = PLACES * lid.side
    inner, outer = (
        float(np.interp(x, out[np.argsort(out)], (height + 0.24 * out)[np.argsort(out)])) for x in (-0.6, 0.6)
    )
    assert abs(inner - outer) < 0.08


def test_the_farther_to_the_side_an_eye_is_seen_from_the_narrower_it_gets(fur: Fur) -> None:
    view, face = _view(fur), Face()
    gaps = []
    for yaw in (0.0, 0.3, 0.6, 0.9, 1.2):
        bones = np.asarray(Skeleton(fur.joints, *fur.arms).move(Pose(head_yaw=yaw)), np.float32).reshape(-1, 3, 4)
        seen = fur.eyes.narrowed(face, view, bones)
        gaps.append(seen.upper_l - seen.lower_l)
    assert all(farther <= nearer + 1e-6 for nearer, farther in zip(gaps, gaps[1:], strict=False))
    assert gaps[0] > 1.4 and 0.8 < gaps[-1] < gaps[0] - 0.4  # half of an almond, and never a slit


@pytest.mark.parametrize("file", [FILE, THIN], ids=["whole", "thin"])
@pytest.mark.parametrize("name", LIDS)
def test_the_lists_of_a_lid_name_tufts_it_has(file: Path, name: str) -> None:
    with np.load(file) as data:
        low, edge, own = (data[f"{name}/{which}"] for which in ("low", "edge", "own"))
        lines = data[f"{name}/upper"], data[f"{name}/lower"]
    assert 0 < len(np.unique(low)) == len(low) < len(own) and low.max() < len(own)
    assert len(np.unique(edge)) == len(edge) and edge.max() < len(own)
    assert sorted(np.concatenate(lines)) == list(range(len(edge)))
    assert not np.isin(edge[lines[0]], low).any() and np.isin(edge[lines[1]], low).all()


# --- the light behind it ----------------------------------------------------------------------------


def test_the_small_copies_of_the_picture_change_in_few_steps_and_are_never_larger_than_it() -> None:
    grains = [brush_module._grain(reach / 4) for reach in range(400)]
    assert grains[0] == 1.0 and min(grains) == 1.0 and grains == sorted(grains)
    assert 2 < len(set(grains)) <= 12


def test_that_light_comes_as_far_into_the_fur_in_a_small_window_as_in_a_large_one(fur: Fur) -> None:
    small, large = (
        Coat(fur).take(Pose(), Face(), framed(fur.camera, fur.photo, side, side)).numbers[92, 3] / side
        for side in (200, 800)
    )
    assert small == pytest.approx(large, rel=1e-3) and 0.02 < small < 0.06


@pytest.mark.parametrize("wide", [-1.0, -0.4, 0.0, 0.7])
@pytest.mark.parametrize("much", [0.15, 0.4, 0.8])
def test_the_lighter_mouth_opens_where_the_whole_one_does(fur: Fur, much: float, wide: float) -> None:
    """A computer without a graphics card gets a mouth with fewer triangles, and its opening is the same."""
    view, bone, face = _view(fur), _head(fur, Pose()), Face(open=much, wide=wide)
    whole, light = (one.jaws.take(face, bone, view, square_of(view)) for one in (fur, load_fur(THIN)))
    assert whole is not None and light is not None
    # Measured apart by 0.0055 at most; side by side in a drawing of the lighter fox the two look the same.
    assert np.abs(whole.numbers[5:, :2] - light.numbers[5:, :2]).max() < 0.0066


def test_the_lighter_mouth_has_at_most_a_quarter_of_the_triangles(fur: Fur) -> None:
    assert 4 * sum(load_fur(THIN).jaws.parts) <= sum(fur.jaws.parts)
