"""Every state of the live conversation has its words."""

from __future__ import annotations

from typing import get_args

import pytest

pytest.importorskip("PySide6")

from app.companion.live.contract import LivePhase, LiveTrouble, LiveView, TaskStep  # noqa: E402
from app.companion.live.wakewords import RecordingPhase, RecordingView  # noqa: E402
from app.companion.ui.live import labels  # noqa: E402
from app.modelstore.downloader import DownloadErrorCode  # noqa: E402
from app.protocol.live import FaultCode, TakeVerdict  # noqa: E402

_TROUBLES = [code for part in get_args(LiveTrouble) for code in get_args(part)]


def test_the_troubles_are_those_of_the_engine_and_of_claude() -> None:
    assert set(get_args(FaultCode)) < set(_TROUBLES)


@pytest.mark.parametrize("trouble", _TROUBLES)
def test_every_trouble_has_words_and_a_known_remedy(trouble: LiveTrouble) -> None:
    text, remedy = labels.trouble(trouble)
    assert text
    assert remedy in get_args(labels.Remedy)
    assert bool(labels.remedy(remedy)) is bool(remedy)


@pytest.mark.parametrize("remedy", get_args(labels.Remedy))
def test_every_remedy_but_none_names_its_button(remedy: labels.Remedy) -> None:
    assert bool(labels.remedy(remedy)) is (remedy != "")


@pytest.mark.parametrize("phase", get_args(LivePhase))
def test_every_phase_has_a_status(phase: LivePhase) -> None:
    assert labels.status(LiveView(phase=phase))


@pytest.mark.parametrize(
    ("view", "status"),
    [
        (LiveView(phase="attentive", muted=True), "Microphone muted"),
        (LiveView(phase="hearing", held=True), "Paused"),
        (LiveView(phase="speaking", muted=True), "Speaking"),
    ],
)
def test_the_status_says_when_the_person_is_not_heard(view: LiveView, status: str) -> None:
    assert labels.status(view) == status


@pytest.mark.parametrize("step", get_args(TaskStep))
def test_every_step_of_a_task_has_words(step: TaskStep) -> None:
    assert labels.step(step)


@pytest.mark.parametrize("code", get_args(DownloadErrorCode))
def test_every_download_trouble_has_words_except_a_cancelled_one(code: DownloadErrorCode) -> None:
    assert bool(labels.download_trouble(code)) is (code != "cancelled")


@pytest.mark.parametrize("phase", get_args(RecordingPhase))
def test_every_recording_phase_but_closed_says_something(phase: RecordingPhase) -> None:
    assert bool(labels.take(RecordingView(phase=phase))) is (phase != "closed")


@pytest.mark.parametrize("verdict", get_args(TakeVerdict))
def test_every_verdict_of_a_take_has_words(verdict: TakeVerdict) -> None:
    said = labels.take(RecordingView(phase="listening", takes=1, verdict=verdict))
    assert said
    assert (said == "Good. Once more") is (verdict == "good")


@pytest.mark.parametrize(
    ("takes", "said"),
    [(0, "Say your phrase now"), (1, "Good. Once more"), (2, "Good. Once more"), (3, "Good. One last time")],
)
def test_it_tells_how_many_takes_are_left(takes: int, said: str) -> None:
    assert labels.take(RecordingView(phase="listening", takes=takes, needed=4)) == said
