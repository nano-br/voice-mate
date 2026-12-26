"""The written conversation of the documentation plays from start to end."""

from __future__ import annotations

from collections.abc import Callable
from typing import get_args

import pytest

pytest.importorskip("PySide6")

from app.companion.live.contract import LiveSnapshot, LiveSound  # noqa: E402
from app.companion.ui.live.demo import DemoLive, Moment  # noqa: E402

MOMENTS: tuple[Moment, ...] = get_args(Moment)


def _demo() -> DemoLive:
    return DemoLive(clock=lambda: 100.0)


def _played(at: float, step: float) -> tuple[LiveSnapshot, list[LiveSound]]:
    demo = _demo()
    sounds: list[LiveSound] = []
    demo.subscribe_sound(sounds.append)
    now = 0.0
    while now < at:
        now = min(at, now + step)
        demo.play_to(now)
    return demo.snapshot(), sounds


def test_it_plays_to_the_end_in_small_steps() -> None:
    demo = _demo()
    snapshot, sounds = _played(demo.seconds, 0.05)
    assert snapshot.view.phase == "asleep"
    assert sounds


def test_the_moments_come_one_after_the_other() -> None:
    demo = _demo()
    times = [demo.when(moment) for moment in MOMENTS]
    assert times == sorted(set(times))
    assert 0 < times[0] and times[-1] < demo.seconds


@pytest.mark.parametrize(
    ("moment", "shows"),
    [
        ("attentive", lambda s: s.view.phase == "attentive"),
        ("hearing", lambda s: s.view.phase == "hearing" and s.view.partial and s.view.notes),
        ("corrected", lambda s: any(note.before for note in s.view.notes)),
        ("thinking", lambda s: s.view.phase == "thinking"),
        ("speaking", lambda s: s.view.phase == "speaking" and s.view.tasks),
        ("asks", lambda s: any(task.ask for task in s.view.tasks)),
        ("result", lambda s: any(task.state == "done" and task.result for task in s.view.tasks)),
        ("asleep", lambda s: s.view.phase == "asleep"),
    ],
)
def test_a_moment_shows_what_its_name_says(moment: Moment, shows: Callable[[LiveSnapshot], object]) -> None:
    demo = _demo()
    demo.play_to(demo.when(moment))
    assert shows(demo.snapshot())


@pytest.mark.parametrize("moment", MOMENTS)
def test_one_jump_and_many_steps_arrive_at_the_same_place(moment: Moment) -> None:
    at = _demo().when(moment)
    assert _played(at, at) == _played(at, 0.037)
