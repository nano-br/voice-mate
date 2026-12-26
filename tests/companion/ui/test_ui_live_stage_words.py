"""The words of the stage (troubles, hints, the guide) and what changes with every frame."""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

pytest.importorskip("PySide6")

from app.companion.contract import LiveSettings  # noqa: E402
from app.companion.live.contract import CallPhrase, LiveModels  # noqa: E402
from app.companion.ui.demo_controller import FakeLiveService  # noqa: E402
from app.companion.ui.live.stage import WAVE_S, Stage  # noqa: E402
from app.modelstore.downloader import Progress  # noqa: E402
from app.protocol.live import Level  # noqa: E402

Events = Callable[..., bool]
HERE = LiveModels(packs=("voice",))
MISSING = LiveModels(packs=("voice",), missing=("voice",))
ARRIVING = LiveModels(packs=("voice",), missing=("voice",), progress=Progress("voice", 1, 2, 1.0, "downloading"))


class Room:
    def __init__(self, events: Events) -> None:
        self.now = 50.0
        self.events = events
        self.service = FakeLiveService()
        self.remedies: list[str] = []
        settings = LiveSettings(talk_hotkey="")
        self.stage = Stage(self.service, lambda: settings, self.remedies.append, clock=lambda: self.now)
        events()

    def publish(self, **changes: object) -> None:
        self.service.publish(**changes)
        self.events()

    def show(self, **view: object) -> None:
        self.service.show(**view)
        self.events()

    def advance(self, seconds: float = 0.02) -> None:
        self.now += seconds
        self.stage.pulse.advance(seconds)


@pytest.fixture
def room(process_events: Events) -> Iterator[Room]:
    room = Room(process_events)
    yield room
    room.stage.detach()


@pytest.mark.parametrize(
    ("trouble", "models", "guide", "remedy"),
    [
        ("", HERE, None, ""),
        ("", MISSING, None, "Download"),
        ("", MISSING, "", ""),  # the first meeting is about to begin
        ("", MISSING, "Welcome", ""),
        ("", ARRIVING, None, ""),
        ("no_cli", HERE, None, "Sign in"),
        ("signed_out", HERE, "Welcome", ""),
        ("speaker_failed", ARRIVING, "Welcome", "Choose another one"),
    ],
)
def test_a_trouble_shows_unless_it_is_already_being_solved(
    room: Room, trouble: str, models: LiveModels, guide: str | None, remedy: str
) -> None:
    room.publish(models=models)
    room.show(trouble=trouble)
    room.stage.guide(guide, aloud=False)
    room.stage.hush()  # past the words of the guide
    assert room.stage.property("remedyName") == remedy
    assert bool(room.stage.property("trouble")) is bool(remedy)
    assert (room.stage.property("act"), room.stage.property("tone")) == (
        ("sorry", "trouble") if remedy else ("idle", "off")
    )


@pytest.mark.parametrize(("models", "remedies"), [(MISSING, ["models"]), (HERE, [])])
def test_fixing_calls_the_remedy_of_what_shows(room: Room, models: LiveModels, remedies: list[str]) -> None:
    room.publish(models=models)
    room.stage.fix()
    assert room.remedies == remedies


@pytest.mark.parametrize(
    ("phase", "phrases", "hint"),
    [
        ("off", (), "Press the button to talk"),
        ("asleep", (), "Say your phrase to call me"),
        ("asleep", (CallPhrase("1", "Ruby"),), "Say “Ruby” to call me"),
        ("thinking", (), ""),
    ],
)
def test_the_hint_says_what_can_be_done_now(room: Room, phase: str, phrases: tuple[CallPhrase, ...], hint: str) -> None:
    room.publish(phrases=phrases)
    room.show(phase=phase)
    assert room.stage.property("hint") == hint


def test_the_hint_names_the_shortcut(process_events: Events) -> None:
    stage = Stage(FakeLiveService(), lambda: LiveSettings(talk_hotkey="ctrl+alt+m"), lambda _remedy: None)
    process_events()
    assert stage.property("hint") == "Press Ctrl+Alt+M or the button to talk"
    stage.detach()


def test_the_download_and_the_guide_come_before_other_hints(room: Room) -> None:
    room.publish(models=ARRIVING)
    assert "arriving" in room.stage.property("hint")
    room.stage.guide("This is me", aloud=False)
    assert room.stage.property("hint") == ""  # the captions have it, as its lips say it
    room.stage.hush()
    assert room.stage.property("hint") == "This is me"
    room.stage.guide("")
    assert room.stage.property("hint") == ""


def test_it_guides_aloud_once_the_voice_is_here(room: Room) -> None:
    room.publish(models=HERE)
    room.stage.guide("Hello there.")
    assert room.service.called("say") == [("Hello there.",)]
    assert room.stage.property("speaking") is False


def test_what_it_is_about_to_say_is_only_written_under_it_when_the_voice_takes_long(room: Room) -> None:
    room.publish(models=HERE)
    room.stage.guide("Hello there.")
    assert room.stage.property("hint") == ""
    assert room.events(lambda: room.stage.property("hint") == "Hello there.")


@pytest.mark.parametrize("models", [LiveModels(), MISSING])
def test_without_the_voice_it_only_moves_its_lips(room: Room, models: LiveModels) -> None:
    room.publish(models=models)
    room.stage.guide("Hello there. Nice to meet you.")
    assert (room.stage.property("act"), room.stage.property("tone"), room.stage.property("speaking")) == (
        "speaking",
        "speaking",
        True,
    )
    assert room.service.called("say") == []
    room.advance(0.6)
    assert room.stage.pulse.property("caption") == "Hello there."
    assert room.stage.pulse.voice()[0] != (0.0,) * 6


def test_the_mimed_words_end_by_themselves(room: Room) -> None:
    room.stage.guide("a")
    assert room.events(lambda: room.stage.property("act") != "speaking")


@pytest.mark.parametrize(
    "stop",
    [
        pytest.param(lambda stage: stage.hush(), id="hush"),
        pytest.param(lambda stage: stage.guide(None), id="no-more-guide"),
    ],
)
def test_stopping_shuts_the_mimed_mouth(room: Room, stop: Callable[[Stage], None]) -> None:
    room.stage.guide("aaaaaaaaaaaaaaaaaaaa")
    room.advance(0.6)
    stop(room.stage)
    room.advance()
    assert room.stage.property("speaking") is False
    assert room.stage.pulse.voice()[0] == (0.0,) * 6


def test_the_level_rises_with_the_microphone_and_falls_when_it_closes(room: Room) -> None:
    for _ in range(10):
        room.service.sound(Level(mic=0.8, voice=1.0))
        room.events()
        room.advance(0.05)
    assert room.stage.pulse.property("heard") > 0.7
    assert room.stage.pulse.property("level") == room.stage.pulse.property("heard")
    for _ in range(40):
        room.advance(0.05)
    assert room.stage.pulse.property("level") < 0.01


def test_its_own_level_follows_its_mouth(room: Room) -> None:
    room.stage.guide("aaaaaaaaaaaaaaaaaaaa")
    for _ in range(20):
        room.advance(0.05)
    mouth, loud = room.stage.pulse.voice()
    assert mouth[0] > 0.5
    assert loud == room.stage.pulse.property("own") > 0.5


def test_the_waves_move_one_sample_at_a_time(room: Room) -> None:
    pulse = room.stage.pulse
    room.service.sound(Level(mic=0.5, voice=1.0))
    room.events()
    pulse.advance(WAVE_S * 1.5)
    assert pulse.property("waveShift") == pytest.approx(0.5)
    assert pulse.property("wavesIn").row(0).toTuple()[:2] == (0.5, 0.0)
    pulse.advance(WAVE_S)
    assert pulse.property("wavesIn").row(0).toTuple()[1] == 0.5
