"""The windows of the live conversation with their real QML, drawn by software and never on the screen."""

from __future__ import annotations

import io
import json
import logging
import os
import re
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import replace
from gettext import GNUTranslations
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest
from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po

pytest.importorskip("PySide6")

from PySide6.QtCore import (  # noqa: E402
    Q_ARG,
    Q_RETURN_ARG,
    QCoreApplication,
    QEvent,
    QMetaObject,
    QObject,
    QPointF,
    QRect,
    QRectF,
    Qt,
)
from PySide6.QtGui import QFontDatabase  # noqa: E402
from PySide6.QtQml import QJSValue, QQmlProperty, qmlContext  # noqa: E402
from PySide6.QtQuick import QQuickItem, QQuickView, QQuickWindow, QSGRendererInterface  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

import app.i18n as i18n_module  # noqa: E402
from app.companion.assistant.claude_code import ClaudeStatus  # noqa: E402
from app.companion.contract import LiveLook, LiveSettings  # noqa: E402
from app.companion.live.contract import (  # noqa: E402
    CallPhrase,
    LiveAsk,
    LiveLine,
    LiveModels,
    LiveNote,
    LiveSnapshot,
    LiveTask,
)
from app.companion.live.wakewords import RecordingView  # noqa: E402
from app.companion.ui.app import CompanionUi  # noqa: E402
from app.companion.ui.demo_controller import FakeController, FakeLiveService  # noqa: E402
from app.companion.ui.live import window as window_module  # noqa: E402
from app.companion.ui.live.fox.item import FoxItem, _FoxRenderer  # noqa: E402
from app.companion.ui.live.setup import Setup  # noqa: E402
from app.companion.ui.live.welcome import STEPS  # noqa: E402
from app.companion.ui.live.window import LiveWindows, _foxes  # noqa: E402
from app.modelstore.downloader import Progress  # noqa: E402
from app.protocol.live import DevicesFound  # noqa: E402

Events = Callable[..., bool]
PAGES = ("companion", "sound", "phrase", "conversation", "models")
DOWNLOADING = LiveModels(("core", "voice"), ("voice",), 145_000_000, Progress("voice", 40, 145, 8.0, "downloading"))
BUSY: dict[str, object] = {
    "notes": (LiveNote(1, "Dinner on Friday"), LiveNote(2, "At eight", before="At seven")),
    "tasks": (
        LiveTask(1, "Book the table", step="browsing", detail="example.com"),
        LiveTask(2, "Write to Bia", ask=LiveAsk("Send the message", "mail bia@example.com")),
        LiveTask(3, "Find a gift", state="done", result="A book about foxes"),
        LiveTask(4, "Read the letter", state="failed"),
    ),
    "lines": (LiveLine(1, "person", "Shall we have dinner?"), LiveLine(2, "assistant", "With pleasure!", cut=True)),
}


class Shown:
    """The real windows over a service and a controller that only pretend."""

    def __init__(
        self, ui: CompanionUi, fake: FakeController, live: FakeLiveService, events: Events, folder: Path
    ) -> None:
        self.fake, self.live, self.events = fake, live, events
        self.placement = folder / "window.json"
        self.remedies: list[str] = []
        self.scripts: list[str] = []  # that a terminal would have run
        self.failures = 0
        self.setup = Setup(ui, live, status=lambda: ClaudeStatus("missing"), terminal=self.scripts.append)
        self.windows = LiveWindows(live, self.setup, self.remedies.append, self._failed, placement=self.placement)

    def _failed(self) -> None:
        self.failures += 1

    def settle(self) -> None:
        self.events(lambda: False, 0.15)

    @property
    def room(self) -> QQuickView:
        assert self.windows._room is not None
        return self.windows._room

    @property
    def fox(self) -> QQuickView:
        assert self.windows._floating is not None
        return self.windows._floating

    @property
    def page(self) -> str:
        return str(self.room.rootObject().property("page"))

    def press(self, key: Qt.Key, modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> None:
        self.room.requestActivate()
        assert self.events(self.room.isActive)
        QTest.keyClick(self.room, key, modifiers)
        self.events()

    def click(self, item: QQuickItem | QPointF, view: QQuickView | None = None) -> None:
        at = item if isinstance(item, QPointF) else _place(item).center()
        QTest.mouseClick(view or self.room, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at.toPoint())
        self.events()

    def write(self, text: str) -> None:
        for letter in text:
            QTest.keyClick(self.room, letter)  # type: ignore[call-overload]
        self.events()


def _drawn(view: QQuickView, kind: str = "", **having: object) -> list[QQuickItem]:
    """What can be seen in a window: of that kind, and with those properties."""
    found, left = list[QQuickItem](), [view.contentItem()]
    while left:
        item = left.pop(0)
        if not item.isVisible():
            continue
        left.extend(item.childItems())
        # What a file calls "component Small: Text" is a "Small", and also a text.
        its_kind = kind in ("", item.metaObject().className().split("_QML")[0]) or item.inherits(kind)
        if its_kind and all(item.property(name) == value for name, value in having.items()):
            found.append(item)
    return found


def _place(item: QQuickItem) -> QRectF:
    """Where it is in its window."""
    return item.mapRectToScene(QRectF(0, 0, item.width(), item.height()))


def _read(item: QQuickItem, name: str) -> object:
    """What only QML can reach: "popup.visible", "Accessible.checked"."""
    context = qmlContext(item)
    assert context is not None
    return QQmlProperty(item, name, context).read()


def _shows(view: QQuickView, item: QQuickItem) -> bool:
    """All of it is inside the window."""
    return bool(QRectF(-0.5, -0.5, view.width() + 1, view.height() + 1).contains(_place(item)))


@pytest.fixture(scope="module", autouse=True)
def drawn_by_software() -> Iterator[None]:
    """A computer that only runs tests may have no graphics at all."""
    before = QQuickWindow.graphicsApi()
    QQuickWindow.setGraphicsApi(QSGRendererInterface.GraphicsApi.Software)
    yield
    QQuickWindow.setGraphicsApi(before)


@pytest.fixture(autouse=True)
def desktop(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Nothing of the real desktop: another app in full screen, the visual effects, the other windows."""
    state = {"full screen": ""}
    monkeypatch.setattr(window_module, "_full_screen_state", lambda: state["full screen"])
    monkeypatch.setattr(window_module, "animations_wanted", lambda: False)
    monkeypatch.setattr(window_module, "to_front", lambda _window: None)
    return state


@pytest.fixture
def live() -> FakeLiveService:
    return FakeLiveService(LiveSnapshot(name="Ruby", devices=DevicesFound(("Mic",), ("Speakers",), "Mic", "Speakers")))


@pytest.fixture
def fake(live: FakeLiveService) -> FakeController:
    controller = FakeController(live=live)
    controller.set_settings(replace(controller.settings(), live=LiveSettings(welcomed=True)))
    return controller


@pytest.fixture
def shown(
    ui: CompanionUi, fake: FakeController, live: FakeLiveService, process_events: Events, tmp_path: Path
) -> Iterator[Shown]:
    made = Shown(ui, fake, live, process_events, tmp_path)
    yield made
    made.windows.release()
    made.setup.detach()
    process_events()


@pytest.fixture
def silent(caplog: pytest.LogCaptureFixture) -> Iterator[None]:
    """What QML complains about is a mistake of ours."""
    with caplog.at_level(logging.WARNING, logger=window_module.__name__):
        yield
        assert [record.getMessage() for record in caplog.records] == []


def _first_time(fake: FakeController) -> None:
    fake.set_settings(replace(fake.settings(), live=LiveSettings(welcomed=False)))


@pytest.mark.usefixtures("silent")
@pytest.mark.parametrize("size", [(1280, 800), (400, 640)], ids=["wide", "narrow"])
def test_every_page_of_the_settings_loads_without_a_complaint(
    shown: Shown, live: FakeLiveService, size: tuple[int, int]
) -> None:
    shown.windows.present()
    shown.room.resize(*size)
    for page in PAGES:
        shown.windows.present(page=page)
        shown.settle()
        assert shown.page == page
    live.publish(models=DOWNLOADING, phrases=(CallPhrase("a", "Hey Ruby"),))
    shown.windows.present(page="models")
    live.publish(recording=RecordingView("listening", 2, 4))
    shown.windows.present(page="phrase")
    shown.settle()


@pytest.mark.usefixtures("silent")
@pytest.mark.parametrize("size", [(1280, 800), (400, 640)], ids=["wide", "narrow"])
def test_every_step_of_the_first_meeting_loads_without_a_complaint(
    shown: Shown, fake: FakeController, live: FakeLiveService, size: tuple[int, int]
) -> None:
    _first_time(fake)
    shown.windows.present()
    shown.room.resize(*size)
    welcome = shown.windows._welcome
    assert welcome is not None
    seen = []
    for _step in STEPS:
        shown.settle()
        seen.append(welcome.property("step"))
        welcome.next()
    assert tuple(seen) == STEPS
    assert shown.page == "welcome"
    welcome.finish(True)
    shown.settle()
    assert (shown.page, live.called("talk")) == ("", [()])


def test_a_device_that_arrives_does_not_change_the_one_that_was_chosen(shown: Shown, live: FakeLiveService) -> None:
    live.publish(devices=DevicesFound(("Mic", "Desk"), ("Speakers",), "Mic", "Speakers"))
    shown.setup.put(input_device="Desk")
    shown.windows.present(page="sound")
    shown.settle()
    (chosen,) = _drawn(shown.room, "Choice", displayText="Desk")
    live.publish(devices=DevicesFound(("Mic", "Desk", "Phone"), ("Speakers",), "Mic", "Speakers"))
    shown.settle()
    assert chosen.property("displayText") == "Desk"


def _written(view: QQuickView) -> list[str]:
    """Every text that can be read in a window, and the names that a screen reader says."""
    items = [item for item in _drawn(view) if item.opacity() > 0]
    texts = [str(item.property("text") or "") for item in items]
    names = [str(_read(item, "Accessible.name") or "") for item in items if qmlContext(item) is not None]
    return sorted(text for text in texts + names if text)


@pytest.mark.usefixtures("silent")
@pytest.mark.parametrize("page", ["", *PAGES, *STEPS])
def test_in_another_language_every_word_is_read_again(
    shown: Shown, fake: FakeController, live: FakeLiveService, speak_marked: Callable[..., None], page: str
) -> None:
    """The same words as in windows that are built from nothing in that language."""
    step = page in STEPS
    if step:
        _first_time(fake)
    live.publish(models=DOWNLOADING, phrases=(CallPhrase("a", "Hey Ruby"),))
    live.show(phase="off" if step else "speaking", **({} if step else BUSY))

    def open_it() -> list[str]:
        shown.windows.present(page="" if step else page)
        shown.room.resize(1280, 800)
        welcome = shown.windows._welcome
        assert welcome is not None
        while step and welcome.property("step") != page:
            welcome.next()
        if page == "claude":  # another thread looks for it, and what the fox says there depends on what it finds
            assert shown.events(lambda: shown.setup.claude_state != "")
        shown.settle()
        return _written(shown.room)

    before = open_it()
    speak_marked()
    shown.windows.retranslate()
    shown.settle()
    changed = _written(shown.room)
    assert changed != before
    shown.windows.release()
    again = open_it()
    assert (Counter(changed) - Counter(again), Counter(again) - Counter(changed)) == (Counter(), Counter())


@pytest.mark.usefixtures("silent")
@pytest.mark.parametrize("look", ["window", "floating"])
def test_a_whole_conversation_is_drawn_without_a_complaint(shown: Shown, live: FakeLiveService, look: str) -> None:
    fake = shown.fake
    fake.set_settings(replace(fake.settings(), live=replace(fake.settings().live, look=look)))  # type: ignore[arg-type]
    shown.windows.present()
    for phase in ("starting", "attentive", "hearing", "thinking", "speaking", "asleep", "off"):
        live.show(phase=phase)
        shown.settle()
    live.show(phase="speaking", **BUSY)
    shown.settle()
    live.show(phase="off", trouble="voice_failed")
    shown.settle()


def test_the_small_fox_and_the_window_take_turns(shown: Shown, fake: FakeController) -> None:
    shown.windows.present()
    assert shown.windows.visible and shown.room.isVisible()
    shown.windows.present("floating")
    assert shown.fox.isVisible() and not shown.room.isVisible()
    shown.windows.present()  # where it is, not where the settings say
    assert shown.fox.isVisible()
    shown.windows.present("window")
    assert shown.room.isVisible() and not shown.fox.isVisible()


def test_settings_and_the_first_meeting_need_the_window(shown: Shown, fake: FakeController) -> None:
    shown.windows.present("floating", page="sound")
    assert shown.room.isVisible() and shown.page == "sound"
    shown.windows.release()
    _first_time(fake)
    shown.windows.present("floating")
    assert shown.room.isVisible()
    shown.settle()
    assert shown.page == "welcome"


@pytest.mark.parametrize(
    ("page", "there"),
    [("", {"Fox", "Glass", "Dock"}), ("sound", {"Fox", "Glass", "QQuickLoader"}), ("welcome", {"Fox", "Glass"})],
    ids=["conversation", "settings", "first meeting"],  # there it is alone at first, to say hello
)
def test_in_the_first_picture_everything_is_already_in_its_place(
    shown: Shown, fake: FakeController, monkeypatch: pytest.MonkeyPatch, page: str, there: set[str]
) -> None:
    """It opened with the fox small in a corner and the controls of a conversation, and then arranged itself."""
    monkeypatch.setattr(window_module, "animations_wanted", lambda: True)
    if page == "welcome":
        _first_time(fake)
    pictures: list[list[tuple[str, QRectF, float]]] = []

    def look() -> None:
        parts = [item for kind in ("Fox", "Glass", "Dock", "QQuickLoader") for item in _drawn(shown.room, kind)]
        pictures.append([(item.metaObject().className().split("_")[0], _place(item), item.opacity()) for item in parts])

    shown.windows.present(page="" if page == "welcome" else page)
    shown.room.frameSwapped.connect(look)
    assert shown.events(lambda: len(pictures) > 1)
    shown.settle()
    assert shown.page == page and pictures[0] == pictures[-1]
    assert {name for name, *_ in pictures[0]} == there


def test_it_says_hello_with_its_first_picture(shown: Shown, fake: FakeController, live: FakeLiveService) -> None:
    _first_time(fake)
    live.publish(models=LiveModels(("core", "voice")))
    shown.windows.present()
    assert live.called("say") == []
    assert shown.events(lambda: live.called("say") == [("Hi! I'm Ruby. Let's get to know each other.",)])


def test_the_small_fox_rises_from_behind_the_taskbar_when_there_is_one_to_see(
    shown: Shown, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(window_module, "animations_wanted", lambda: True)
    wardrobe = SimpleNamespace(fur=None, failed=False)
    monkeypatch.setattr(FoxItem, "wardrobe", wardrobe)
    tops: list[float] = []
    shown.windows.present("floating")
    [fox] = _drawn(shown.fox, "Fox")
    shown.fox.frameSwapped.connect(lambda: tops.append(_place(fox).top()))
    assert shown.events(lambda: len(tops) > 5)  # its fur is still being read
    assert min(tops) >= shown.fox.height()
    wardrobe.fur = object()
    assert shown.events(lambda: tops[-1] < shown.fox.height() - 200, 2.0)
    assert max(tops) == tops[0]  # and never comes from above


def test_without_a_fox_to_see_its_place_over_the_taskbar_can_still_be_clicked(
    shown: Shown, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(FoxItem, "wardrobe", SimpleNamespace(fur=None, failed=True))
    shown.windows.present("floating")
    [fox] = _drawn(shown.fox, "Fox")
    assert shown.events(lambda: _place(fox).top() < shown.fox.height() - 200, 2.0)


def test_the_first_meeting_does_not_open_over_a_conversation(
    shown: Shown, fake: FakeController, live: FakeLiveService
) -> None:
    _first_time(fake)
    live.show(phase="attentive")
    shown.windows.present()
    shown.settle()
    assert shown.page == ""


def test_what_the_person_picks_in_the_window_is_kept_but_not_full_screen(shown: Shown, fake: FakeController) -> None:
    shown.windows.present()
    shell = shown.windows._shell
    assert shell is not None
    shell.show("full")
    assert shell.property("look") == "full"
    shell.show("floating")
    shown.setup.save()
    assert shown.events(lambda: fake.settings().live.look == "floating")


def test_closing_puts_the_conversation_to_rest_and_gives_the_memory_back_later(
    shown: Shown, live: FakeLiveService, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown.windows._forget.setInterval(1)
    shown.windows.present(page="sound")
    shown.room.close()
    assert shown.events(lambda: shown.windows._engine is None)
    assert live.called("rest") == [()]
    assert not shown.windows.visible
    shown.windows.present()  # and it can come back
    assert shown.windows.visible and shown.page == ""


def test_the_first_meeting_is_silent_while_its_window_is_closed(
    shown: Shown, fake: FakeController, live: FakeLiveService, monkeypatch: pytest.MonkeyPatch
) -> None:
    _first_time(fake)
    live.publish(models=DOWNLOADING)
    shown.windows.present()
    shown.settle()
    said: list[tuple[str, bool]] = []
    stage = shown.windows._stage
    assert stage is not None
    monkeypatch.setattr(stage, "guide", lambda text, *, aloud=True: said.append((text, aloud)))
    shown.room.close()
    live.publish(models=LiveModels(("core", "voice")))
    shown.settle()
    assert said == []

    shown.windows.present()
    shown.settle()
    assert said == [("There it is! Now you can hear me.", True)]


def test_the_fox_waits_on_the_taskbar_unless_it_was_sent_away(shown: Shown) -> None:
    shown.windows.wait()
    assert shown.fox.isVisible()
    shell = shown.windows._shell
    assert shell is not None
    shell.dismiss()
    shell.left()
    assert not shown.windows.visible
    shown.windows.wait()
    assert not shown.windows.visible
    assert not shown.windows.tell("It is ready")
    shown.windows.present("floating")  # it was called
    assert shown.fox.isVisible()


def test_news_do_not_cover_an_app_in_full_screen(shown: Shown, desktop: dict[str, str]) -> None:
    desktop["full screen"] = "busy"
    assert not shown.windows.tell("It is ready")
    desktop["full screen"] = ""
    assert shown.windows.tell("It is ready")
    assert shown.fox.isVisible()


def test_news_do_not_close_a_window_that_is_open(shown: Shown) -> None:
    shown.windows.present("window")
    assert not shown.windows.tell("It is ready")
    assert shown.room.isVisible()
    shown.windows.close()
    assert shown.windows.tell("It is ready")
    assert shown.fox.isVisible()


@pytest.mark.parametrize("state", ["busy", "presentation"])
def test_the_fox_only_comes_to_wait_when_the_film_is_over(
    shown: Shown, live: FakeLiveService, desktop: dict[str, str], state: str
) -> None:
    live.show(phase="asleep")
    desktop["full screen"] = state
    for _again in range(2):
        shown.windows.wait()
        assert not shown.fox.isVisible()
        assert not shown.fox.rootObject().property("alive")
    desktop["full screen"] = ""
    shown.windows._make_way()
    assert shown.fox.isVisible() and shown.fox.rootObject().property("alive")


@pytest.mark.parametrize(
    ("state", "phase", "stays"),
    [
        ("busy", "asleep", False),
        ("busy", "attentive", True),
        ("presentation", "asleep", False),
        ("presentation", "attentive", False),
        ("", "asleep", True),
    ],
)
def test_the_fox_makes_way_for_a_film_and_comes_back(
    shown: Shown, live: FakeLiveService, desktop: dict[str, str], state: str, phase: str, stays: bool
) -> None:
    live.show(phase=phase)
    shown.windows.present("floating")
    desktop["full screen"] = state
    shown.windows._make_way()
    assert shown.fox.isVisible() is stays
    desktop["full screen"] = ""
    shown.windows._make_way()
    assert shown.fox.isVisible()


def test_the_window_opens_with_the_size_it_had(shown: Shown) -> None:
    shown.windows.present()
    shown.room.resize(700, 560)
    shown.windows.close()
    assert json.loads(shown.placement.read_text(encoding="utf-8"))["room"]["width"] == 700
    shown.windows.release()
    shown.windows.present()
    assert (shown.room.width(), shown.room.height()) == (700, 560)


def test_the_fox_is_where_it_was_left_also_after_the_app_ends(shown: Shown) -> None:
    shown.windows.present("floating")
    place = shown.fox.x() - 150
    shown.fox.setX(place)
    shown.windows.release()
    shown.windows.release()  # with nothing left to keep
    shown.windows.present("floating")
    assert shown.fox.x() == place


@pytest.mark.parametrize("look", ["window", "floating"])
def test_a_file_that_is_missing_does_not_leave_half_a_window(
    shown: Shown, look: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    with monkeypatch.context() as missing:
        missing.setattr(window_module, "QML", tmp_path)
        for _again in range(2):
            with pytest.raises(RuntimeError, match="could not be loaded"):
                shown.windows.present(look)  # type: ignore[arg-type]
    shown.windows.present(look)  # type: ignore[arg-type]
    assert shown.windows.visible


@pytest.mark.parametrize(
    "kept",
    [
        "",
        "[]",
        '{"room": 3, "fox": {"screen": "gone"}}',
        '{"room": {"width": null, "height": "tall"}, "fox": {"x": Infinity, "screen": 3}}',
    ],
)
def test_a_broken_place_file_is_ignored(shown: Shown, kept: str) -> None:
    shown.placement.write_text(kept, encoding="utf-8")
    shown.windows.present()
    shown.windows.present("floating")
    assert shown.fox.isVisible()


def test_a_computer_without_graphics_is_told_and_does_not_end_the_app(shown: Shown) -> None:
    shown.windows.present()
    shown.room.sceneGraphError.emit(QQuickWindow.SceneGraphError.ContextNotAvailable, "no device")
    assert shown.events(lambda: shown.failures == 1)


def test_the_keys_of_the_window(shown: Shown, live: FakeLiveService) -> None:
    shown.windows.present()
    shown.press(Qt.Key.Key_Space)
    assert live.called("talk") == [()]
    live.show(phase="attentive")
    shown.press(Qt.Key.Key_M, Qt.KeyboardModifier.ControlModifier)
    assert live.called("mute") == [(True,)]
    shell = shown.windows._shell
    assert shell is not None
    shown.press(Qt.Key.Key_F11)
    assert shell.property("look") == "full"
    shown.press(Qt.Key.Key_Escape)
    assert shell.property("look") == "window"


def test_typing_anywhere_starts_writing(shown: Shown) -> None:
    shown.windows.present()
    shown.press(Qt.Key.Key_H)
    root: QObject = shown.room.rootObject()
    assert root.property("typing") is True
    shown.windows.present(page="sound")
    assert root.property("typing") is False


LONG = (
    "So I was thinking about our trip in March. First we could spend two days in Lisbon, then take the train to Porto, "
    "and then, I am not sure, maybe rent a car to visit the vineyards of the Douro without any hurry. "
    "Could you check the prices of the flights and tell me which week is the cheapest?"
)


def _speaker(view: QQuickView) -> QObject:
    return next(
        found
        for found in view.rootObject().findChildren(QObject)
        if found.metaObject().className().startswith("Speaker_QML")
    )


def _places(found: object) -> list[int]:
    """A list that QML made."""
    found = found.toVariant() if isinstance(found, QJSValue) else found
    assert isinstance(found, list)
    return [int(place) for place in found]


def _lines(speaker: QObject, how: str, text: str, room: float) -> list[str]:
    """What each line would say."""
    begins = QMetaObject.invokeMethod(  # type: ignore[call-overload]
        speaker,
        how,
        Qt.ConnectionType.DirectConnection,
        Q_RETURN_ARG("QVariant"),
        Q_ARG("QVariant", text),
        Q_ARG("QVariant", room),
    )
    at = _places(begins)
    return [text[here:there].strip() for here, there in zip(at, [*at[1:], len(text)], strict=True)]


@pytest.mark.parametrize("look", ["window", "floating"])
def test_no_word_of_a_long_speech_changes_line(shown: Shown, live: FakeLiveService, look: str) -> None:
    fake = shown.fake
    fake.set_settings(replace(fake.settings(), live=replace(fake.settings().live, look=look)))  # type: ignore[arg-type]
    shown.windows.present()
    speaker = _speaker(shown.room if look == "window" else shown.fox)
    words = LONG.split(" ")
    before: list[int] = []
    for count in range(1, len(words) + 1):
        heard, sure = " ".join(words[:count]), " ".join(words[: max(0, count - 2)])
        for stable in (len(sure), len(heard)):
            live.show(phase="hearing", partial=heard, stable=stable)
            shown.events()
            begins = _places(speaker.property("lines"))
            assert begins[: len(before)] == before
            before = begins
    gone = speaker.property("gone")
    assert (gone, speaker.property("words").count("<br>")) == (len(before) - 3, 2)
    assert "cheapest?" in speaker.property("words")
    assert "So I was thinking" not in speaker.property("words")


def test_the_lines_of_an_answer_are_about_as_long_as_each_other(shown: Shown) -> None:
    shown.windows.present()
    speaker = _speaker(shown.room)
    answer = "I sent the invitation to everybody, and they will all be there on Thursday at eleven."
    filled, even = _lines(speaker, "broken", answer, 700.0), _lines(speaker, "balanced", answer, 700.0)
    assert len(even) == len(filled) > 1
    assert max(map(len, even)) - min(map(len, even)) <= max(map(len, filled)) - min(map(len, filled))
    assert " ".join(even) == answer


def test_a_language_without_spaces_is_broken_into_lines_too(shown: Shown) -> None:
    shown.windows.present()
    speaker = _speaker(shown.room)
    said = "我在想我们三月的旅行。首先我们可以在里斯本待两天，然后坐火车去波尔图，之后也许租一辆车。" * 2
    lines = _lines(speaker, "broken", said, 500.0)
    assert len(lines) > 2
    assert "".join(lines) == said
    assert not [line for line in lines if line[0] in "。，"]


# --- questions, and everything that must stay in reach of the hand ------------------------------

COMMAND = "<b>del</b> /q " + " ".join(f"C:\\Pictures\\holiday-{number:03}.jpg" for number in range(120))
MUTE = "Mute the microphone  (Ctrl+M)"
QUESTIONS = (
    LiveTask(1, "Clean the pictures", ask=LiveAsk("Can I run this command?", COMMAND)),
    LiveTask(2, "Write to Bia", ask=LiveAsk("Can I send this message?", "mail bia@example.com")),
)


@pytest.mark.parametrize(
    ("look", "size"),
    [("window", (1280, 800)), ("window", (400, 640)), ("window", (380, 520)), ("floating", None)],
    ids=["wide", "narrow", "smallest", "fox"],
)
def test_all_of_a_command_can_be_read_and_both_answers_are_in_sight(
    shown: Shown, live: FakeLiveService, look: str, size: tuple[int, int] | None
) -> None:
    fake = shown.fake
    fake.set_settings(replace(fake.settings(), live=replace(fake.settings().live, look=look)))  # type: ignore[arg-type]
    shown.windows.present()
    view = shown.room if look == "window" else shown.fox
    if size is not None:
        view.resize(*size)
    live.show(phase="attentive", tasks=QUESTIONS[:1])
    shown.settle()
    [command] = _drawn(view, "QQuickText", text=COMMAND)  # as it is, also what looks like a tag
    [roll] = [item for item in _drawn(view, "QQuickFlickable") if item.isAncestorOf(command)][-1:]
    assert roll.property("contentHeight") > roll.height() >= 48
    for answer in ("Allow", "Don't allow"):
        [button] = _drawn(view, "PillButton", text=answer)
        assert _shows(view, button)
    roll.forceActiveFocus()
    for _press in range(200):
        QTest.keyClick(view, Qt.Key.Key_Down)
    assert roll.property("contentY") == roll.property("contentHeight") - roll.height()


@pytest.mark.parametrize("phase", ["off", "attentive"])
def test_the_answers_stay_in_sight_while_they_write(shown: Shown, live: FakeLiveService, phase: str) -> None:
    shown.windows.present()
    shown.room.resize(380, 520)
    live.show(phase=phase, tasks=QUESTIONS[:1])
    shown.settle()
    shown.press(Qt.Key.Key_H)
    for _wait in range(4):  # the line to write in slides into its place
        shown.settle()
    [line] = _drawn(shown.room, "TextBar")
    for answer in ("Allow", "Don't allow"):
        [button] = _drawn(shown.room, "PillButton", text=answer)
        assert _shows(shown.room, button)
        assert not _place(line).intersects(_place(button))


def test_one_question_at_a_time_and_the_next_one_does_not_take_the_same_key(
    shown: Shown, live: FakeLiveService
) -> None:
    shown.windows.present()
    shown.room.resize(400, 640)
    live.show(phase="attentive", tasks=QUESTIONS)
    shown.settle()
    [first] = _drawn(shown.room, "TaskCard")
    assert first.property("id") == 1
    [allow] = _drawn(shown.room, "PillButton", text="Allow")
    allow.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    shown.press(Qt.Key.Key_Space)
    assert live.called("decide") == [(1, True)]
    live.show(phase="attentive", tasks=QUESTIONS[1:])
    shown.settle()
    [second] = _drawn(shown.room, "TaskCard")
    assert second.property("id") == 2
    before = live.called("talk")
    shown.press(Qt.Key.Key_Space)
    assert live.called("decide") == [(1, True)]
    assert len(live.called("talk")) == len(before) + 1  # it belongs to the window again


def test_the_button_with_the_keyboard_is_pressed_with_space(shown: Shown, live: FakeLiveService) -> None:
    shown.windows.present()
    live.show(phase="attentive")
    shown.settle()
    [mute] = _drawn(shown.room, "IconButton", label=MUTE)
    mute.forceActiveFocus(Qt.FocusReason.TabFocusReason)
    shown.press(Qt.Key.Key_Space)
    assert (live.called("mute"), live.called("talk")) == ([(True,)], [])


def test_the_fox_turns_to_what_appears_beside_it(shown: Shown, live: FakeLiveService) -> None:
    shown.windows.present()
    shown.room.resize(1280, 800)
    root = shown.room.rootObject()
    assert shown.events(lambda: bool(root.property("settled")))
    [fox] = _drawn(shown.room, "FoxItem")
    assert isinstance(fox, FoxItem)
    actor = fox._actor
    for things in ({"notes": BUSY["notes"]}, {"tasks": BUSY["tasks"]}):
        actor._shown = (0.0, 0.0)
        live.show(phase="speaking", **things)
        shown.settle()
        assert actor._shown[0] > 0.8 and actor._shown_until > actor._t - 1.0  # the panel is at its left
    actor._shown = (0.0, 0.0)
    root.setProperty("page", "sound")
    shown.settle()
    assert actor._shown[0] > 0.5


@pytest.mark.usefixtures("silent")
@pytest.mark.parametrize("look", ["window", "floating"])
def test_a_slow_computer_is_spared_and_the_fox_stays(shown: Shown, look: LiveLook) -> None:
    shown.windows.present(look)
    shown.settle()
    view = shown.room if look == "window" else shown.fox
    (fox,) = _foxes(view)
    drawn = []
    for ease in (0, 1, 2):
        shown.windows._pace._ease_to(ease)
        shown.settle()
        drawn.append((fox.fixedColorBufferWidth(), fox.fixedColorBufferHeight()))
        assert fox.isVisible()
    assert drawn[0] == drawn[1] == (0, 0)  # as many points as the screen has
    if (tall := fox.height() * view.devicePixelRatio()) <= 300:
        assert drawn[2] == (0, 0)  # that few already
    else:
        assert drawn[2] == pytest.approx((300 * fox.width() / fox.height(), 300), abs=1), tall


@pytest.mark.parametrize("look", ["window", "floating"])
def test_the_pace_of_a_window_knows_its_pictures_and_who_draws_them(
    shown: Shown, live: FakeLiveService, monkeypatch: pytest.MonkeyPatch, look: LiveLook
) -> None:
    pace, steps, drawn_with = shown.windows._pace, list[tuple[float, float]](), list[object]()
    monkeypatch.setattr(pace, "step", lambda took, due: steps.append((took, due)))
    monkeypatch.setattr(pace, "drawn_with", drawn_with.append)
    shown.windows.present(look)
    live.show(phase="speaking")
    view = shown.room if look == "window" else shown.fox
    for ease, due in enumerate((1 / 60, 0.033, 0.066)):  # the first of them by a clock of its own
        pace._ease_to(ease)
        shown.settle()
        steps.clear()
        assert shown.events(lambda: len(steps) > 2)
        for took, asked in steps:
            assert 0.0 < took < 5.0 and asked == pytest.approx(due)  # seconds, both

    pace._pictures = 7
    view.resize(view.width() + 20, view.height())
    assert shown.events(lambda: pace._pictures == 0)

    drawn_with.clear()
    monkeypatch.setattr(view, "rhi", lambda: "the graphics card")
    view.sceneGraphInitialized.emit()
    assert drawn_with == ["the graphics card"]

    view.hide()
    shown.events()
    pace._stepped, pace._held = True, None
    for held in (None, view):  # Qt asks for the same picture again
        QCoreApplication.sendEvent(view, QEvent(QEvent.Type.UpdateRequest))
        assert pace._held is held


@pytest.mark.parametrize("look", ["window", "floating"])
def test_the_fox_of_a_window_lets_go_of_what_the_graphics_card_had(shown: Shown, look: LiveLook) -> None:
    shown.windows.present(look)
    shown.settle()
    view, let_go = shown.room if look == "window" else shown.fox, list[bool]()
    [fox] = _foxes(view)
    fox._renderer = cast(_FoxRenderer, SimpleNamespace(release=lambda: let_go.append(True)))
    view.sceneGraphInvalidated.emit()
    assert let_go == [True] and fox._renderer is None


def test_the_panel_of_a_narrow_window_leaves_the_controls_in_reach(shown: Shown, live: FakeLiveService) -> None:
    shown.windows.present()
    shown.room.resize(400, 640)
    live.show(phase="attentive", **BUSY)
    shown.settle()
    root = shown.room.rootObject()
    [count] = [button for button in _drawn(shown.room, "PillButton") if "4" in str(button.property("text"))]
    shown.click(count)
    shown.settle()
    assert root.property("over") is True
    [mute] = _drawn(shown.room, "IconButton", label=MUTE)
    shown.click(mute)
    assert live.called("mute") == [(True,)]
    [panel] = _drawn(shown.room, "SidePanel")
    inside = _place(panel)
    shown.click(QPointF(inside.center().x(), inside.top() + 3))  # a gap between the things in it
    assert root.property("over") is True
    shown.click(QPointF(3, inside.center().y()))  # beside it
    assert root.property("over") is False


def test_escape_leaves_one_thing_at_a_time(shown: Shown, live: FakeLiveService) -> None:
    shown.windows.present()
    root, shell = shown.room.rootObject(), shown.windows._shell
    assert shell is not None
    shown.press(Qt.Key.Key_F11)
    shown.press(Qt.Key.Key_H)
    assert (root.property("typing"), shell.property("look")) == (True, "full")
    shown.press(Qt.Key.Key_Escape)
    assert (root.property("typing"), shell.property("look")) == (False, "full")
    shown.press(Qt.Key.Key_Escape)
    assert shell.property("look") == "window"
    shown.press(Qt.Key.Key_Space)  # the keyboard is of the window again
    assert live.called("talk") == [()]
    shown.press(Qt.Key.Key_O)
    assert root.property("typing") is True


def test_escape_undoes_what_was_written_in_a_setting(shown: Shown) -> None:
    shown.windows.present(page="companion")
    shown.settle()
    field = _drawn(shown.room, "Field")[0]
    before = field.property("text")
    shown.click(field)
    shown.press(Qt.Key.Key_X)
    assert field.property("text") != before
    shown.press(Qt.Key.Key_Escape)
    assert (field.property("text"), shown.page) == (before, "companion")
    shown.press(Qt.Key.Key_Escape)
    assert shown.page == ""


def test_a_name_keeps_the_way_it_sounds_until_there_is_another_one(shown: Shown) -> None:
    values = shown.setup.property("values")
    shown.setup.put(name="Mate", name_said="Meit")
    shown.windows.present(page="companion")
    shown.room.resize(1280, 800)
    shown.settle()
    [name], [sound] = (_drawn(shown.room, "Field", text=text) for text in ("Mate", "Meit"))
    shown.click(name)
    shown.press(Qt.Key.Key_X)
    assert values.value("name_said") == ""
    shown.press(Qt.Key.Key_Escape)  # it was a mistake
    assert (values.value("name"), values.value("name_said")) == ("Mate", "Meit")

    shown.click(sound)
    shown.press(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    shown.press(Qt.Key.Key_Delete)
    assert values.value("name_said") == "" and sound.isVisible()  # they are writing it again
    shown.press(Qt.Key.Key_M)
    assert values.value("name_said").lower() == "m"


def test_escape_closes_an_open_list_and_not_the_settings(shown: Shown) -> None:
    shown.windows.present(page="sound")
    shown.settle()
    choice = _drawn(shown.room, "Choice")[0]
    shown.click(choice)
    shown.settle()
    assert _read(choice, "popup.visible") is True
    before = choice.property("highlightedIndex")
    shown.press(Qt.Key.Key_Down)  # opened with the mouse, it goes on with the keyboard
    assert choice.property("highlightedIndex") == before + 1
    shown.press(Qt.Key.Key_Escape)
    shown.settle()
    assert (_read(choice, "popup.visible"), shown.page) == (False, "sound")
    shown.press(Qt.Key.Key_Escape)
    assert shown.page == ""


def test_a_screen_reader_hears_what_is_chosen_and_what_the_arrows_pass_by(shown: Shown) -> None:
    shown.windows.present(page="conversation")
    shown.settle()
    choice = _drawn(shown.room, "Choice")[0]
    context = qmlContext(choice)
    assert context is not None
    options = context.engine().toScriptValue(choice.property("options")).toVariant()
    at = int(choice.property("currentIndex"))
    label = choice.property("label")
    assert label and _read(choice, "Accessible.name") == f"{label}: {options[at]['name']}"
    shown.click(choice)
    shown.settle()
    shown.press(Qt.Key.Key_Down)
    assert _read(choice, "Accessible.name") == f"{label}: {options[at + 1]['name']}"  # not taken yet, only passed by
    assert _read(choice, "Accessible.description") == options[at + 1]["note"]
    rows = [row for row in _drawn(shown.room) if row.property("highlighted") is not None and row.isVisible()]
    assert [_read(row, "Accessible.selected") for row in rows].count(True) == 1
    shown.press(Qt.Key.Key_Escape)
    shown.settle()
    assert _read(choice, "Accessible.name") == f"{label}: {options[at]['name']}"


def test_a_screen_reader_hears_which_of_a_few_is_chosen(shown: Shown) -> None:
    shown.windows.present(page="conversation")
    shown.settle()
    few = [item for item in _drawn(shown.room) if qmlContext(item) and _read(item, "Accessible.selectable")]
    said = {str(_read(item, "Accessible.name")): _read(item, "Accessible.selected") for item in few}
    pages = {name: chosen for name, chosen in said.items() if ":" not in name}
    waits = {name: chosen for name, chosen in said.items() if name.startswith("How long I wait for you: ")}
    assert list(pages.values()).count(True) == list(waits.values()).count(True) == 1
    assert len(pages) == len(PAGES) and len(waits) == 3


def test_a_tip_does_not_take_the_escape_of_the_window(shown: Shown) -> None:
    shown.windows.present("full")
    shown.settle()
    words = "Write instead of talking"
    [write] = _drawn(shown.room, "IconButton", label=words)
    QTest.mouseMove(shown.room, _place(write).center().toPoint())
    assert shown.events(lambda: _drawn(shown.room, "QQuickText", text=words) != [])
    shown.press(Qt.Key.Key_Escape)
    assert shown.windows._shell is not None
    assert shown.windows._shell.property("look") == "window"


@pytest.mark.parametrize("page", ["companion", "conversation"])
def test_what_has_the_keyboard_is_always_in_sight(shown: Shown, page: str) -> None:
    shown.windows.present(page=page)
    shown.room.resize(400, 640)
    shown.settle()
    [sheet] = _drawn(shown.room, "SettingsSheet")
    seen = list[QQuickItem]()
    for _press in range(40):
        shown.press(Qt.Key.Key_Tab)
        held = shown.room.activeFocusItem()
        if sheet.isAncestorOf(held):
            seen.append(held)
            assert _place(sheet).contains(_place(held)), held
    assert len({id(item) for item in seen}) > 5


@pytest.mark.parametrize("trouble", ["no_cli", "microphone_denied", "voice_failed", "limit"])
def test_what_is_wrong_fits_in_the_smallest_window(shown: Shown, live: FakeLiveService, trouble: str) -> None:
    shown.windows.present()
    shown.room.resize(380, 520)
    live.show(phase="off", trouble=trouble)
    shown.settle()
    [bar] = _drawn(shown.room, "TroubleBar")
    assert _shows(shown.room, bar)
    for part in _drawn(shown.room, "QQuickText") + _drawn(shown.room, "PillButton"):
        if bar.isAncestorOf(part):
            assert _place(bar).contains(_place(part))
            assert not part.property("truncated")


@pytest.mark.parametrize("size", [(1280, 800), (400, 640), (380, 520)], ids=["wide", "narrow", "smallest"])
def test_the_download_does_not_cover_what_is_said(shown: Shown, live: FakeLiveService, size: tuple[int, int]) -> None:
    shown.windows.present()
    shown.room.resize(*size)
    live.publish(models=DOWNLOADING)
    live.show(phase="hearing", partial=LONG, stable=len(LONG))
    shown.settle()
    [download], [captions] = _drawn(shown.room, "DownloadBar"), _drawn(shown.room, "Captions")
    [dock] = _drawn(shown.room, "Dock")
    assert not _place(download).intersects(_place(captions))
    assert not _place(download).intersects(_place(dock))


def test_the_chosen_one_is_told_to_a_screen_reader_also_after_a_second_click(
    shown: Shown, fake: FakeController
) -> None:
    _first_time(fake)
    shown.windows.present()
    welcome = shown.windows._welcome
    assert welcome is not None
    while welcome.property("step") != STEPS[-1]:
        welcome.next()
        shown.settle()
    cards = _drawn(shown.room, "LookCard")
    chosen = [_read(card, "Accessible.checked") for card in cards]
    assert sorted(chosen, key=bool) == [False, True]
    shown.click(cards[chosen.index(True)])
    assert [_read(card, "Accessible.checked") for card in cards] == chosen
    shown.click(cards[chosen.index(False)])
    assert [_read(card, "Accessible.checked") for card in cards] == [not was for was in chosen]


def _last_step(shown: Shown) -> None:
    shown.windows.present()
    shown.room.resize(1280, 800)
    welcome = shown.windows._welcome
    assert welcome is not None
    while welcome.property("step") != STEPS[-1]:
        welcome.next()
        shown.settle()


@pytest.mark.usefixtures("silent")
def test_who_used_the_app_before_is_offered_the_shortcut_and_the_strip(
    shown: Shown, fake: FakeController, live: FakeLiveService
) -> None:
    live.publish(models=LiveModels(("core", "voice")))
    before = replace(fake.settings(), dictation_bar="off", live=LiveSettings(welcomed=False, talk_hotkey=""))
    fake.set_settings(before)
    _last_step(shown)
    [chord], [bars] = _drawn(shown.room, "HotkeyField"), _drawn(shown.room, "Choice")
    [step] = _drawn(shown.room, "StepReady")
    assert step.property("words") == "Click my icon near the clock, and I come."

    shown.click(chord)
    assert shown.setup.property("capturing")
    shown.setup.press(Qt.Key.Key_Control, Qt.KeyboardModifier.ControlModifier.value)
    assert "Ctrl" in shown.setup.property("chord")
    assert step.property("words") == "Click my icon near the clock, and I come."  # nothing was chosen yet
    chosen = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
    shown.setup.press(Qt.Key.Key_M, chosen.value)
    assert shown.events(lambda: fake.settings().live.talk_hotkey == "ctrl+alt+m")
    assert "Ctrl+Alt+M" in step.property("words")
    assert _drawn(shown.room, "HotkeyField") == [chord]  # it does not leave while the person looks at it

    shown.setup.put(dictation_bar="fox")
    assert shown.events(lambda: fake.settings().dictation_bar == "fox")
    assert _drawn(shown.room, "Choice") == [bars]


def test_who_is_new_is_not_asked_about_what_is_already_on(shown: Shown, fake: FakeController) -> None:
    new = LiveSettings(welcomed=False)
    fake.set_settings(replace(fake.settings(), dictation_bar="fox", live=new))
    assert new.talk_hotkey != ""
    _last_step(shown)
    assert _drawn(shown.room, "LookCard") != []
    assert _drawn(shown.room, "HotkeyField") == _drawn(shown.room, "Choice") == []


def test_a_double_click_moves_one_step_and_installs_once(shown: Shown, fake: FakeController) -> None:
    _first_time(fake)
    shown.windows.present()
    shown.settle()
    welcome = shown.windows._welcome
    assert welcome is not None

    def twice(button: QQuickItem) -> None:
        at = _place(button).center().toPoint()
        for _click in range(2):
            QTest.mouseClick(shown.room, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at)
        shown.settle()

    twice(next(button for button in _drawn(shown.room, "PillButton") if button.height() == 42))
    assert welcome.property("step") == STEPS[1] == "claude"
    twice(_drawn(shown.room, "PillButton", text="Install")[0])
    assert len(shown.scripts) == 1


@pytest.mark.parametrize("moves", [True, False], ids=["movement", "reduced"])
def test_what_repeats_stops_when_nobody_can_see_it(
    shown: Shown, live: FakeLiveService, monkeypatch: pytest.MonkeyPatch, *, moves: bool
) -> None:
    monkeypatch.setattr(window_module, "animations_wanted", lambda: moves)
    shown.windows.present()
    shown.room.resize(1280, 800)
    live.show(phase="attentive", tasks=(LiveTask(1, "Book the table", step="browsing"),))
    shown.settle()

    drawn = _drawn(shown.room)  # Python forgets the children of what it lets go of
    loops = [
        found
        for item in drawn
        for found in item.findChildren(QObject, options=Qt.FindChildOption.FindDirectChildrenOnly)
        if found.metaObject().className().startswith("Loop_QML")
    ]
    assert len(loops) == 3  # the dots of what it is doing
    assert {loop.property("running") for loop in loops} == {moves}
    shown.room.hide()
    shown.events()
    assert {loop.property("running") for loop in loops} == {False}


def test_the_fox_stands_whole_on_a_low_screen(shown: Shown) -> None:
    shown.windows.present("floating")

    class Low:
        @staticmethod
        def availableGeometry() -> QRect:  # noqa: N802 (Qt)
            return QRect(0, 0, 1024, 560)

    window_module.stand(shown.fox, 100_000, Low)  # type: ignore[arg-type]
    shown.settle()
    assert shown.fox.geometry() == QRect(1024 - 420 + 8, 0, 420, 560)
    [fox] = _drawn(shown.fox, "Fox")
    assert _place(fox).top() >= 0


# --- the files themselves ------------------------------------------------------------------------

QML = Path(window_module.__file__).parent / "qml"


def _blocks(source: str, kind: str) -> Iterator[str]:
    """What is written directly inside each `kind {`, without the things inside it."""
    for opening in re.finditer(rf"\b{kind} \{{", source):
        depth, own = 1, ""
        for letter in source[opening.end() :]:
            depth += {"{": 1, "}": -1}.get(letter, 0)
            if depth == 0:
                break
            if depth == 1:
                own += letter
        yield own


def test_no_text_is_read_as_html_by_accident() -> None:
    """A text from outside, as a command that waits for a yes, would be drawn without its tags."""
    unsaid = [
        f"{file.name}: {' '.join(block.split())[:60]}"
        for file in sorted(QML.glob("*.qml"))
        for block in _blocks(file.read_text(encoding="utf-8"), "Text")
        if "textFormat:" not in block
    ]
    assert unsaid == []


FONTS = ("segoeui.ttf", "seguisb.ttf", "segoeuib.ttf", "segmdl2.ttf", "msyh.ttc")


@pytest.fixture(scope="module")
def fonts() -> Iterator[None]:
    """The letters of Windows: without a screen Qt has none, and draws every one as wide as it is tall."""
    files = [Path(os.environ.get("WINDIR", "C:/Windows"), "Fonts", name) for name in FONTS]
    if not all(file.is_file() for file in files):
        pytest.skip("the fonts of Windows are not here")
    ours = [QFontDatabase.addApplicationFont(str(file)) for file in files]
    yield
    for font in ours:
        QFontDatabase.removeApplicationFont(font)


@pytest.fixture(params=["en", "pt_BR", "es", "ru", "zh_CN"])
def language(request: pytest.FixtureRequest, ui: CompanionUi, monkeypatch: pytest.MonkeyPatch) -> str:
    """The app as whoever reads that language sees it, from the catalog that is translated."""
    assert ui is not None  # its fixture chooses English, so it comes first
    name = str(request.param)
    compiled = io.BytesIO()
    with (Path(i18n_module._LOCALES_DIR) / name / "LC_MESSAGES" / "voicemate.po").open("rb") as catalog:
        write_mo(compiled, read_po(catalog))
    compiled.seek(0)
    monkeypatch.setattr(i18n_module, "_translation", GNUTranslations(compiled))
    return name


def _spilling(view: QQuickView) -> list[str]:
    """The texts that do not fit: shortened, wider than their place, or beyond the edge of what holds them."""
    spilling = list[str]()
    for text in _drawn(view, "QQuickText"):
        words, place = str(text.property("text")), _place(text)
        if words.strip() == "" or text.opacity() == 0:
            continue
        holders, around = list[QQuickItem](), text.parentItem()
        while around is not None:
            holders.append(around)
            around = around.parentItem()
        beyond = any(
            holder.width() > 0
            and not _place(holder).left() - 1 <= place.left() <= place.right() <= _place(holder).right() + 1
            for holder in holders
        )
        if text.property("truncated") or text.property("contentWidth") > text.width() + 1 or beyond:
            spilling.append(words)
    return spilling


@pytest.mark.usefixtures("fonts")
@pytest.mark.parametrize("size", [(1100, 720), (380, 560)], ids=["wide", "narrow"])
def test_no_text_is_cut_in_any_language(
    language: str, shown: Shown, fake: FakeController, live: FakeLiveService, size: tuple[int, int]
) -> None:
    live.publish(phrases=(CallPhrase("a", "Hey Ruby"),))
    shown.windows.present()
    shown.room.resize(*size)
    cut = {}
    for page in PAGES:
        shown.windows.present(page=page)
        shown.settle()
        assert shown.page == page
        cut[page] = _spilling(shown.room)
    assert {where: texts for where, texts in cut.items() if texts} == {}, language


@pytest.mark.usefixtures("fonts")
@pytest.mark.parametrize("size", [(1100, 720), (380, 560)], ids=["wide", "narrow"])
def test_the_name_of_no_voice_is_written_over_the_ends_of_the_list(
    language: str, shown: Shown, size: tuple[int, int]
) -> None:
    shown.windows.present(page="companion")
    shown.room.resize(*size)
    for spoken in ("pt", "en"):
        shown.setup.put(language=spoken)
        for voice in shown.setup.property("voices"):
            shown.setup.put(voice=voice["value"])
            shown.settle()
            (picker,) = _drawn(shown.room, "VoicePicker")
            texts = [text for text in _drawn(shown.room, "QQuickText") if picker.isAncestorOf(text)]
            assert voice["name"] in [text.property("text") for text in texts]
            for one, other in combinations(texts, 2):
                assert not _place(one).intersects(_place(other)), (one.property("text"), other.property("text"))


@pytest.mark.usefixtures("fonts")
@pytest.mark.parametrize("size", [(1100, 720), (380, 560)], ids=["wide", "narrow"])
def test_no_text_of_the_first_meeting_is_cut_in_any_language(
    language: str, shown: Shown, fake: FakeController, live: FakeLiveService, size: tuple[int, int]
) -> None:
    before = replace(fake.settings(), dictation_bar="off", live=LiveSettings(welcomed=False, talk_hotkey=""))
    fake.set_settings(before)
    live.publish(models=DOWNLOADING)
    shown.windows.present()
    shown.room.resize(*size)
    welcome = shown.windows._welcome
    assert welcome is not None
    cut = {}
    for step in STEPS:
        shown.settle()
        assert welcome.property("step") == step
        cut[step] = _spilling(shown.room)
        welcome.next()
    assert {where: texts for where, texts in cut.items() if texts} == {}, language


def test_a_mouse_that_moves_keeps_the_motion_smooth_and_one_that_rests_does_not(shown: Shown) -> None:
    shown.windows.present()
    shown.settle()
    [clock] = [
        o
        for o in shown.room.rootObject().findChildren(QObject)
        if o.metaObject().indexOfMethod("follow(QVariant)") >= 0
    ]
    [afterglow] = [timer for timer in clock.findChildren(QObject) if timer.property("interval") == 2500]

    def moved(x: float) -> bool:
        QMetaObject.invokeMethod(afterglow, "stop")
        QMetaObject.invokeMethod(clock, "follow", Q_ARG("QVariant", QPointF(x, 10.0)))
        return bool(afterglow.property("running"))

    assert moved(10.0) and not moved(10.0) and moved(11.0)
    # And while it moves on, nothing stops and starts again: that would keep the next picture from ever being due.
    changes: list[bool] = []
    clock.livelyChanged.connect(lambda: changes.append(bool(clock.property("lively"))))
    for x in range(20, 25):
        QMetaObject.invokeMethod(clock, "follow", Q_ARG("QVariant", QPointF(x, 10.0)))
    assert False not in changes
