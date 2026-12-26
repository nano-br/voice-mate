"""The strip that shows what is being dictated: what it tells, when it is there, and what it draws."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import get_args

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.companion.contract import CompanionSnapshot, DictationBarLook, DictationOutcome, TrayState  # noqa: E402
from app.companion.live.contract import DictationView  # noqa: E402
from app.companion.ui import dictation_bar as bar_module  # noqa: E402
from app.companion.ui.app import CompanionUi  # noqa: E402
from app.companion.ui.demo_controller import FakeController, FakeLiveService  # noqa: E402
from app.companion.ui.dictation_bar import (  # noqa: E402
    BarKind,
    BarView,
    DictationBar,
    DictationStrip,
    Face,
    Peek,
    next_view,
)
from app.protocol.live import Level  # noqa: E402

Events = Callable[..., bool]
KEYS = "Ctrl+Alt+V"


def _snapshot(state: TrayState, since: float | None = None, outcome: DictationOutcome = "") -> CompanionSnapshot:
    return CompanionSnapshot(tray_state=state, flow="clipboard", recording_since=since, outcome=outcome)


@pytest.fixture(autouse=True)
def moving(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bar_module, "animations_wanted", lambda: True)


@pytest.fixture
def live() -> FakeLiveService:
    return FakeLiveService()


@pytest.fixture
def look() -> list[DictationBarLook]:
    return ["fox"]


@pytest.fixture
def bar(qapp: QApplication, live: FakeLiveService, look: list[DictationBarLook]) -> Iterator[DictationBar]:
    made = DictationBar(live, lambda: look[0], lambda _flow: KEYS)
    yield made
    made.stop()


@pytest.fixture
def strip(qapp: QApplication) -> Iterator[DictationStrip]:
    made = DictationStrip()
    yield made
    made.close()


# --- what there is to tell ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("before", "state", "outcome", "heard", "kind"),
    [
        ("off", "idle", "", DictationView(), "off"),
        ("off", "recording", "", DictationView("opening"), "opening"),
        ("opening", "recording", "", DictationView("listening"), "listening"),
        ("off", "recording", "", DictationView(), "listening"),  # an engine that does not tell the words
        ("listening", "transcribing", "", DictationView("writing", "one two", 7), "writing"),
        ("writing", "transcribing", "copying", DictationView(), "writing"),
        ("writing", "idle", "copying", DictationView(), "writing"),  # the clipboard comes after the engine
        ("writing", "ready", "copied", DictationView(), "copied"),
        ("writing", "warning", "copied", DictationView(), "copied"),  # the microphone has a problem, the text does not
        ("copied", "ready", "copied", DictationView(), "copied"),
        ("copied", "idle", "copied", DictationView(), "copied"),  # it leaves on its own
        ("writing", "idle", "not_copied", DictationView(), "not_copied"),
        ("writing", "idle", "nothing", DictationView(), "nothing"),
        ("off", "ready", "copied", DictationView(), "off"),  # the strip was turned on in the meantime
        ("off", "idle", "copying", DictationView(), "off"),
        ("listening", "idle", "", DictationView(), "off"),  # cancelled
        ("writing", "idle", "", DictationView(), "off"),  # it was for the assistant
        ("writing", "error", "", DictationView(), "off"),  # the notification tells
        ("listening", "thinking", "", DictationView(), "off"),  # Claude is at it: its own window tells
        ("writing", "speaking", "copied", DictationView(), "off"),
    ],
)
def test_the_strip_tells_what_becomes_of_a_dictation(
    before: BarKind, state: TrayState, outcome: DictationOutcome, heard: DictationView, kind: BarKind
) -> None:
    assert next_view(BarView(before), _snapshot(state, outcome=outcome), heard).kind == kind


def test_the_words_stay_while_the_last_ones_are_written_down() -> None:
    listening = next_view(BarView(), _snapshot("recording", 12.5), DictationView("listening", "one two thr", 7))

    writing = next_view(listening, _snapshot("transcribing"), DictationView())

    assert listening == BarView("listening", "one two thr", 7, 12.5)
    assert writing == BarView("writing", "one two thr", 11, 12.5)
    assert next_view(writing, _snapshot("idle", outcome="copying"), DictationView()) == writing


# --- the strip in the app -----------------------------------------------------------------------------


def test_the_words_of_the_service_reach_the_screen(
    bar: DictationBar, live: FakeLiveService, process_events: Events
) -> None:
    assert bar.strip is None  # nothing is built before the first dictation

    bar.show_snapshot(_snapshot("recording"))
    strip = bar.strip
    assert strip is not None and strip.isVisible()
    assert strip.words() == "Speak, and press Ctrl+Alt+V when you are done"

    live.publish(dictation=DictationView("listening", "The meeting moved", 11))
    assert process_events(lambda: strip.words() == "The meeting moved")


def test_the_microphone_is_followed_only_while_it_is_open(
    bar: DictationBar, live: FakeLiveService, process_events: Events
) -> None:
    bar.show_snapshot(_snapshot("recording"))
    strip = bar.strip
    assert strip is not None
    live.sound(Level(mic=0.8, voice=1.0))
    process_events()
    strip.advance(0.3)
    loud = strip._loudness

    bar.show_snapshot(_snapshot("transcribing"))
    live.sound(Level(mic=0.8, voice=1.0))
    process_events()
    strip.advance(1.0)

    assert loud > 0.7
    assert strip._loudness < 0.01


def test_it_says_when_the_text_can_be_pasted_and_leaves(bar: DictationBar) -> None:
    bar.show_snapshot(_snapshot("recording"))
    bar.show_snapshot(_snapshot("transcribing"))
    bar.show_snapshot(_snapshot("idle", outcome="copying"))
    strip = bar.strip
    assert strip is not None
    assert strip.words() == "Writing it down…"
    bar.show_snapshot(_snapshot("ready", outcome="copied"))
    assert strip.words() == "Copied. Press Ctrl+V where you want it"

    strip.advance(1.5)
    strip._tick()
    assert strip.isVisible()
    strip.advance(1.0)
    strip._tick()
    assert not strip.isVisible()
    assert not strip._timer.isActive()  # nothing runs while nobody dictates

    bar.show_snapshot(_snapshot("idle", outcome="copied"))
    assert not strip.isVisible()
    bar.show_snapshot(_snapshot("recording"))
    assert strip.isVisible()


@pytest.mark.parametrize(
    ("outcome", "words", "stays"),
    [
        ("nothing", "I didn't hear anything", 2.0),
        ("not_copied", "I couldn't copy it. The text is safe in VoiceMate", 3.5),
    ],
)
def test_it_says_when_there_is_nothing_to_paste(
    bar: DictationBar, outcome: DictationOutcome, words: str, stays: float
) -> None:
    for state in ("recording", "transcribing"):
        bar.show_snapshot(_snapshot(state))  # type: ignore[arg-type]
    bar.show_snapshot(_snapshot("idle", outcome=outcome))
    strip = bar.strip
    assert strip is not None
    assert strip.words() == words
    strip.advance(stays)
    strip._tick()
    assert strip.isVisible()  # long enough to be read
    strip.advance(1.0)
    strip._tick()
    assert not strip.isVisible()


def test_a_cancelled_dictation_leaves_at_once(bar: DictationBar) -> None:
    bar.show_snapshot(_snapshot("recording"))
    assert bar.strip is not None
    bar.strip.advance(1.0)

    bar.show_snapshot(_snapshot("idle"))
    bar.strip.advance(0.4)
    bar.strip._tick()

    assert not bar.strip.isVisible()


def test_nothing_is_shown_to_who_does_not_want_it(bar: DictationBar, look: list[DictationBarLook]) -> None:
    look[0] = "off"
    bar.show_snapshot(_snapshot("recording"))
    assert bar.strip is None


def test_the_fox_stays_away_when_only_the_words_are_wanted(bar: DictationBar, look: list[DictationBarLook]) -> None:
    look[0] = "words"
    bar.show_snapshot(_snapshot("recording"))
    assert bar.strip is not None
    bar.strip.advance(1.0)
    words = _drawn(bar.strip)

    look[0] = "fox"
    bar.strip.tell(bar.view, fox=True, keys=KEYS)
    fox = _drawn(bar.strip)

    assert _painted(words, 0, 60) == 0  # nothing above the strip
    assert _painted(fox, 0, 60) > 500


def test_it_never_takes_the_keyboard_nor_a_click(bar: DictationBar) -> None:
    bar.show_snapshot(_snapshot("recording"))
    assert bar.strip is not None
    flags = bar.strip.windowFlags()
    assert flags & Qt.WindowType.WindowDoesNotAcceptFocus
    assert flags & Qt.WindowType.WindowTransparentForInput
    assert flags & Qt.WindowType.WindowStaysOnTopHint
    assert bar.strip.testAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)


def test_it_works_for_an_engine_without_the_live_service(qapp: QApplication) -> None:
    bar = DictationBar(None, lambda: "fox", lambda _flow: "")
    try:
        bar.show_snapshot(_snapshot("recording"))
        assert bar.strip is not None
        assert bar.strip.words() == "Speak, I'm listening"
        bar.show_snapshot(_snapshot("transcribing"))
        assert bar.strip.words() == "Writing it down…"
    finally:
        bar.stop()


def test_it_lets_go_of_everything_when_the_app_closes(
    bar: DictationBar, live: FakeLiveService, process_events: Events
) -> None:
    bar.show_snapshot(_snapshot("recording"))
    bar.stop()

    live.publish(dictation=DictationView("listening", "too late", 8))
    live.sound(Level(mic=1.0, voice=1.0))
    process_events()
    bar.show_snapshot(_snapshot("recording"))

    assert bar.strip is None


def test_the_app_shows_it_and_knows_the_shortcut(ui: CompanionUi, fake: FakeController, process_events: Events) -> None:
    fake.publish(tray_state="recording", flow="clipboard")
    assert process_events(lambda: ui.dictation_bar.strip is not None)
    strip = ui.dictation_bar.strip
    assert strip is not None
    assert strip.words() == "Speak, and press Ctrl+Alt+V when you are done"

    fake.set_settings(replace(fake.settings(), dictation_bar="off"))
    fake.publish(tray_state="transcribing", flow="clipboard")
    assert process_events(lambda: ui.dictation_bar.view.kind == "off")


# --- what it draws ------------------------------------------------------------------------------------


def _drawn(strip: DictationStrip) -> QImage:
    picture = QImage(strip.size(), QImage.Format.Format_ARGB32_Premultiplied)
    picture.fill(Qt.GlobalColor.transparent)
    painter = QPainter(picture)
    strip.render(painter, strip.rect().topLeft())
    painter.end()
    return picture


def _painted(picture: QImage, top: int, bottom: int) -> int:
    """Points with something in them, between two heights."""
    return sum(
        picture.pixelColor(x, y).alpha() > 40 for y in range(top, bottom, 2) for x in range(0, picture.width(), 2)
    )


@pytest.mark.parametrize("kind", [kind for kind in get_args(BarKind) if kind != "off"])
def test_every_moment_is_drawn(strip: DictationStrip, kind: BarKind) -> None:
    strip.tell(BarView("listening", "one two", 3, 1.0), fox=True, keys=KEYS)
    strip.advance(0.5)
    text = "one two three" if kind in ("listening", "writing") else ""
    strip.tell(BarView(kind, text, 3, 1.0), fox=True, keys=KEYS)
    strip.advance(0.5)

    assert _painted(_drawn(strip), 0, strip.height()) > 2000


def test_the_strip_grows_with_the_words_up_to_a_limit(strip: DictationStrip) -> None:
    strip.tell(BarView("listening", "one", 0), fox=False, keys=KEYS)
    strip.advance(2.0)
    short = strip._width
    strip.tell(BarView("listening", "one two three four", 3), fox=False, keys=KEYS)
    strip.advance(2.0)
    longer = strip._width
    strip.tell(BarView("listening", "one two three four " * 20, 3), fox=False, keys=KEYS)
    strip.advance(2.0)

    assert short < longer < strip._width <= bar_module.WIDEST


def test_the_first_word_stays_in_its_place_until_they_do_not_fit(strip: DictationStrip) -> None:
    said = ["word"] * 4
    strip.tell(BarView("listening", " ".join(said)), fox=True, keys="")
    strip.advance(1)
    while strip._whole <= strip._room():
        assert strip._begin() == 0  # although the strip still has to grow
        said.append("word")
        strip.tell(BarView("listening", " ".join(said)), fox=True, keys="")
    begins = [strip._begin()]
    for _step in range(60):
        strip.advance(0.02)
        begins.append(strip._begin())
    assert begins[0] == pytest.approx(0, abs=0.01)
    assert begins == sorted(begins, reverse=True)
    assert begins[-1] == pytest.approx(strip._room() - strip._whole, abs=0.5)


def test_new_words_fade_in_and_those_that_changed_do_not_stay(strip: DictationStrip) -> None:
    strip.tell(BarView("listening", "one tree", 3), fox=False, keys=KEYS)
    strip.advance(1.0)
    assert strip._fresh == []

    strip.tell(BarView("listening", "one three", 3), fox=False, keys=KEYS)
    assert [start for start, _born in strip._fresh] == [5]  # "one t" was there already
    strip.tell(BarView("listening", "on", 0), fox=False, keys=KEYS)
    assert strip._fresh == []


def test_who_wants_nothing_to_move_gets_it_still(strip: DictationStrip, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bar_module, "animations_wanted", lambda: False)
    strip.tell(BarView("listening"), fox=True, keys=KEYS)
    strip.advance(0.02)
    before = _drawn(strip)
    strip.advance(3.0)

    assert strip._here == 1.0
    assert strip._face == "awake"  # it does not blink
    assert _drawn(strip) == before


def test_the_fox_blinks_and_its_face_follows_the_dictation(strip: DictationStrip) -> None:
    strip.tell(BarView("listening"), fox=True, keys=KEYS)
    seen: set[Face] = set()
    for _ in range(500):
        strip.advance(0.02)
        seen.add(strip._face)
    assert seen == {"awake", "half", "shut"}

    kinds: dict[BarKind, Face] = {"writing": "reading", "copied": "happy", "nothing": "sorry"}
    for kind, face in kinds.items():
        strip.tell(BarView(kind), fox=True, keys=KEYS)
        strip.advance(0.02)
        assert strip._face == face


def test_every_picture_of_the_fox_is_there(qapp: QApplication) -> None:
    sizes = {name: bar_module._picture(name).size() for name in (*get_args(Face), "paws")}
    assert set(sizes) == {*get_args(Face), "paws"} == set(_names(Peek))
    faces = {(size.width(), size.height()) for name, size in sizes.items() if name != "paws"}
    assert len(faces) == 1  # they take each other's place
    assert sizes["paws"].width() == next(iter(faces))[0] > 0


def _names(kind: object) -> list[str]:
    """The names of a Literal made of others."""
    names: list[str] = []
    for part in get_args(kind):
        names += [part] if isinstance(part, str) else _names(part)
    return names
