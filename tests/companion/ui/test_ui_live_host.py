"""When the live conversation appears, and what it tells while nobody is looking."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import replace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QSystemTrayIcon  # noqa: E402

from app.companion.contract import EngineMode, LiveLook, LiveSettings, Notification  # noqa: E402
from app.companion.live.contract import LiveAsk, LiveModels, LiveTask  # noqa: E402
from app.companion.ui.app import CompanionUi  # noqa: E402
from app.companion.ui.demo_controller import FakeController, FakeLiveService  # noqa: E402
from app.companion.ui.live import host as host_module  # noqa: E402
from app.companion.ui.live import window as window_module  # noqa: E402
from app.companion.ui.live.host import LiveHost  # noqa: E402
from app.modelstore.downloader import Progress  # noqa: E402

Events = Callable[..., bool]
TASK = LiveTask(1, "book the table", step="browsing")


class FakeWindows:
    """What host.py asks of `LiveWindows`."""

    built: list[FakeWindows] = []
    draws = True

    def __init__(
        self,
        _service: object,
        _setup: object,
        remedy: Callable[[str], None],
        failed: Callable[[], None],
        **_more: object,
    ) -> None:
        self.remedy, self.failed = remedy, failed
        self.active = False
        self.appears = True
        self.calls: list[object] = []
        FakeWindows.built.append(self)

    def present(self, look: LiveLook | None = None, *, focus: bool = True, page: str = "") -> None:
        if not FakeWindows.draws:
            raise RuntimeError("Room.qml could not be loaded")
        self.calls.append(page or ("present", focus))

    def wait(self) -> None:
        if not FakeWindows.draws:
            raise RuntimeError("Floating.qml could not be loaded")
        self.calls.append("wait")

    def tell(self, news: str) -> bool:
        if not FakeWindows.draws:
            raise RuntimeError("Floating.qml could not be loaded")
        self.calls.append(("tell", news))
        return self.appears

    def retranslate(self) -> None:
        self.calls.append("retranslate")

    def release(self) -> None:
        self.calls.append("release")


@pytest.fixture
def live() -> FakeLiveService:
    return FakeLiveService()


@pytest.fixture
def fake(live: FakeLiveService) -> FakeController:
    controller = FakeController(live=live)
    _look(controller, "window")
    return controller


@pytest.fixture(autouse=True)
def windows(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[FakeWindows]]:
    monkeypatch.setattr(window_module, "LiveWindows", FakeWindows)
    monkeypatch.setattr(host_module, "_TELL_MS", 1)
    monkeypatch.setattr(FakeWindows, "draws", True)
    FakeWindows.built = []
    yield FakeWindows.built


def _look(fake: FakeController, look: LiveLook, *, welcomed: bool = True, **changes: object) -> None:
    live = LiveSettings(look=look, welcomed=welcomed)
    fake.set_settings(replace(fake.settings(), live=live, **changes))  # type: ignore[arg-type]


def _shown(ui: CompanionUi) -> list[Notification]:
    return ui.notifications.shown


def test_it_appears_when_the_conversation_calls_it_without_taking_the_keyboard(
    ui: CompanionUi, live: FakeLiveService, windows: list[FakeWindows], process_events: Events
) -> None:
    live.show(phase="starting")
    process_events()
    assert not windows  # nothing was loaded
    live.publish(calls=1)
    live.show(phase="attentive")
    assert process_events(lambda: bool(windows))
    assert windows[0].calls == [("present", False)]
    live.publish(calls=2)
    assert process_events(lambda: len(windows[0].calls) == 2)
    assert len(windows) == 1


def test_another_language_only_reaches_the_windows_that_exist(ui: CompanionUi, windows: list[FakeWindows]) -> None:
    assert ui.live is not None
    ui.live.retranslate()
    assert not windows
    ui.show_live()
    ui.live.retranslate()
    assert windows[0].calls[-1] == "retranslate"


def test_the_tray_talks_to_it_by_its_name(
    ui: CompanionUi, live: FakeLiveService, windows: list[FakeWindows], process_events: Events
) -> None:
    assert ui.tray is not None and ui.tray.talk_action is not None
    live.publish(name="Amber")
    ui.tray.menu.aboutToShow.emit()
    assert ui.tray.talk_action.text() == "Talk to Amber\tCtrl+Alt+M"
    ui.tray.talk_action.trigger()
    assert windows[0].calls == [("present", True)]
    assert live.called("talk") == [()]
    live.show(phase="attentive")
    ui.tray.talk_action.trigger()  # it is listening already: it only comes to the front
    assert live.called("talk") == [()]
    assert len(windows[0].calls) == 2


def test_there_is_nothing_to_talk_to_where_it_does_not_run(process_events: Events) -> None:
    companion = CompanionUi(FakeController(), tray_available=True, exit_app=lambda: None)
    assert companion.live is None
    assert companion.tray is not None
    assert companion.tray.talk_action is companion.tray.panel_action is companion.status_window.talk_button is None
    companion.show_live()
    companion.talk_live()
    companion.show_live_settings()
    assert not companion.status_window.isVisible()
    companion.tray.open_action.trigger()
    assert companion.status_window.isVisible()  # there it is the main window
    companion.status_window.hide()
    companion.tray.hide()
    companion.deleteLater()
    process_events()


def test_the_first_time_they_meet_before_they_talk(
    ui: CompanionUi, fake: FakeController, live: FakeLiveService, windows: list[FakeWindows], process_events: Events
) -> None:
    _look(fake, "floating", welcomed=False)
    ui.talk_live()
    assert windows[0].calls == [("present", True)]
    assert not live.called("talk")
    live.show(phase="asleep")
    process_events()
    assert "wait" not in windows[0].calls


def test_it_is_what_opens_with_the_app_and_the_status_window_stays_at_hand(
    ui: CompanionUi, windows: list[FakeWindows]
) -> None:
    assert ui.tray is not None
    ui.start(show_window=True)
    ui.handle_command("show")
    ui.tray.open_action.trigger()
    ui.tray.tray.activated.emit(QSystemTrayIcon.ActivationReason.Trigger)
    assert windows[0].calls == [("present", True)] * 4
    assert not ui.status_window.isVisible()
    assert ui.tray.panel_action is not None
    ui.tray.panel_action.trigger()
    assert ui.status_window.isVisible()


def test_the_other_windows_lead_to_it(
    ui: CompanionUi, live: FakeLiveService, windows: list[FakeWindows], process_events: Events
) -> None:
    button = ui.status_window.talk_button
    assert button is not None and (button.text(), button.toolTip()) == ("Talk to Ruby", "Ctrl+Alt+M")
    button.click()
    assert windows[0].calls == [("present", True)] and live.called("talk")
    ui.show_settings()
    assert ui.settings_dialog is not None
    (settings,) = (button for button in ui.settings_dialog.buttons.buttons() if button.text() == "Live conversation...")
    settings.click()
    assert windows[0].calls[-1] == "companion"
    assert ui.settings_dialog.isVisible()  # with what was being changed there


@pytest.mark.parametrize("later", [False, True])
def test_where_it_cannot_be_drawn_the_rest_goes_on(
    ui: CompanionUi,
    fake: FakeController,
    live: FakeLiveService,
    windows: list[FakeWindows],
    process_events: Events,
    monkeypatch: pytest.MonkeyPatch,
    later: bool,
) -> None:
    fake.set_settings(replace(fake.settings(), engine_mode="light"))
    if later:  # the graphics are only asked for when the window shows
        ui.show_main()
        windows[0].failed()
    else:
        monkeypatch.setattr(FakeWindows, "draws", False)
    ui.show_main()
    assert ui.status_window.isVisible()
    assert windows[0].calls[-1] == "release"
    (told,) = _shown(ui)
    assert (told.title, told.action) == ("Ruby cannot appear on this computer", "open_logs")
    ui.talk_live()
    assert live.called("talk")
    _look(fake, "floating")
    live.show(phase="asleep")
    live.publish(calls=1)
    process_events()
    assert len(windows) == 1 and windows[0].calls[-1] == "release"
    assert len(_shown(ui)) == 1


def test_a_fox_that_cannot_be_drawn_is_told_once_and_loses_no_news(
    ui: CompanionUi,
    fake: FakeController,
    live: FakeLiveService,
    windows: list[FakeWindows],
    process_events: Events,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(FakeWindows, "draws", False)
    _look(fake, "floating")
    live.show(phase="asleep")
    assert process_events(lambda: bool(_shown(ui)))
    live.show(phase="asleep", tasks=(TASK,))
    live.show(phase="asleep", tasks=(replace(TASK, state="done"),))
    assert process_events(lambda: len(_shown(ui)) > 1)
    assert [note.title for note in _shown(ui)] == ["Ruby cannot appear on this computer", "Ruby finished a task"]
    assert windows[0].calls == ["release"]


@pytest.mark.parametrize("arrives_first", [False, True])
def test_the_news_are_told_by_windows_when_the_fox_fails_to_tell_them(
    ui: CompanionUi,
    fake: FakeController,
    live: FakeLiveService,
    process_events: Events,
    monkeypatch: pytest.MonkeyPatch,
    arrives_first: bool,
) -> None:
    _look(fake, "floating")
    if arrives_first:
        live.show(phase="asleep")
        process_events()
    monkeypatch.setattr(FakeWindows, "draws", False)
    live.show(tasks=(TASK,))
    live.show(tasks=(replace(TASK, state="done"),))
    assert process_events(lambda: len(_shown(ui)) > 1)
    assert _shown(ui)[-1].title == "Ruby finished a task"


@pytest.mark.parametrize(
    ("look", "looking", "told"), [("window", False, 1), ("window", True, 0), ("floating", False, 0)]
)
def test_it_says_when_what_was_missing_has_arrived(
    ui: CompanionUi,
    fake: FakeController,
    live: FakeLiveService,
    windows: list[FakeWindows],
    process_events: Events,
    look: LiveLook,
    looking: bool,
    told: int,
) -> None:
    _look(fake, look)
    live.publish(
        models=LiveModels(("core", "voice"), ("voice",), 10, progress=Progress("voice", 1, 10, 5.0, "downloading"))
    )
    process_events()
    if looking:
        ui.show_live()
        windows[0].active = True
    live.publish(models=LiveModels(("core", "voice")))
    process_events()
    assert [note.title for note in _shown(ui)] == ["Ruby is ready to talk"] * told
    if look == "floating":
        assert windows[0].calls == [("tell", "My voice and my hearing are here. Shall we talk?")]
    live.publish(calls=0)
    process_events()
    assert len(_shown(ui)) == told  # once


def test_the_fox_shows_that_it_waits_for_its_phrase_only_when_it_is_the_fox_they_chose(
    ui: CompanionUi, fake: FakeController, live: FakeLiveService, windows: list[FakeWindows], process_events: Events
) -> None:
    live.show(phase="asleep")
    process_events()
    assert not windows
    live.show(phase="off")
    process_events()
    _look(fake, "floating")
    live.show(phase="asleep")
    assert process_events(lambda: bool(windows))
    assert windows[0].calls == ["wait"]


@pytest.mark.parametrize(
    ("task", "title", "message", "level"),
    [
        (
            replace(TASK, state="done", result="Friday at eight,\nfor four."),
            "Ruby finished a task",
            "book the table\nFriday at eight, for four.",
            "info",
        ),
        (replace(TASK, state="failed", result=""), "Ruby could not finish a task", "book the table", "warning"),
        (
            replace(TASK, ask=LiveAsk("Send the form", "POST https://example.com")),
            "Ruby needs your permission",
            "Send the form",
            "warning",
        ),
    ],
)
def test_the_end_of_a_task_is_told_when_nobody_would_see_it(
    ui: CompanionUi,
    live: FakeLiveService,
    windows: list[FakeWindows],
    process_events: Events,
    task: LiveTask,
    title: str,
    message: str,
    level: str,
) -> None:
    live.show(phase="off", tasks=(TASK,))
    live.show(phase="off", tasks=(task,))
    assert process_events(lambda: bool(_shown(ui)))
    (shown,) = _shown(ui)
    assert (shown.title, shown.message, shown.level) == (title, message, level)
    assert not windows
    ui.notifications.on_clicked()
    assert windows[0].calls == [("present", True)]
    assert not live.called("talk")  # the microphone stays closed


def test_the_fox_comes_up_to_tell_it_and_windows_does_when_she_cannot(
    ui: CompanionUi, fake: FakeController, live: FakeLiveService, windows: list[FakeWindows], process_events: Events
) -> None:
    _look(fake, "floating")
    live.show(tasks=(TASK,))
    live.show(tasks=(replace(TASK, state="done"),))
    assert process_events(lambda: bool(windows))
    assert windows[0].calls == [("tell", "I finished: book the table")]
    assert not _shown(ui)
    windows[0].appears = False  # sent away, or a film has the whole screen
    live.show(tasks=(replace(TASK, state="done"), replace(TASK, id=2)))
    live.show(tasks=(replace(TASK, state="done"), replace(TASK, id=2, state="failed")))
    assert process_events(lambda: bool(_shown(ui)))
    assert windows[0].calls[-1] == ("tell", "I could not finish: book the table")


def test_what_is_told_out_loud_or_seen_needs_no_notification(
    ui: CompanionUi, live: FakeLiveService, windows: list[FakeWindows], process_events: Events
) -> None:
    def ends(phase: str) -> None:
        live.show(phase=phase, tasks=(TASK,))
        live.show(phase=phase, tasks=(replace(TASK, state="done"),))
        process_events()

    ends("attentive")
    assert not _shown(ui)
    ui.show_live()
    windows[0].active = True
    ends("off")
    assert not _shown(ui)
    windows[0].active = False
    ends("off")
    assert _shown(ui)


def test_who_wants_few_notifications_does_not_get_these(
    ui: CompanionUi, fake: FakeController, live: FakeLiveService, process_events: Events
) -> None:
    _look(fake, "window", notify_level="errors")
    live.show(tasks=(TASK,))
    live.show(tasks=(replace(TASK, state="done"),))
    process_events()
    assert not _shown(ui)


def test_what_was_cancelled_or_was_there_before_is_not_news(
    ui: CompanionUi, live: FakeLiveService, process_events: Events
) -> None:
    live.show(tasks=(replace(TASK, state="done"), replace(TASK, id=2)))
    process_events()
    live.show(tasks=(replace(TASK, state="done"), replace(TASK, id=2, state="cancelled")))
    process_events()
    assert not _shown(ui)


def test_each_problem_has_something_that_can_be_done(
    ui: CompanionUi,
    fake: FakeController,
    live: FakeLiveService,
    windows: list[FakeWindows],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[str] = []
    monkeypatch.setattr(os, "startfile", opened.append, raising=False)
    ui.show_live()
    for what in ("sound", "privacy", "claude", "devices", "models", "logs", ""):
        windows[0].remedy(what)
    assert opened == ["ms-settings:sound", "ms-settings:privacy-microphone"]
    assert windows[0].calls == [("present", True), "conversation", "sound"]
    assert live.called("install_models") and fake.called("open_logs")


def test_it_ends_with_the_app(
    ui: CompanionUi, live: FakeLiveService, windows: list[FakeWindows], process_events: Events
) -> None:
    ui.show_live()
    ui.quit_app()
    assert windows[0].calls[-1] == "release"
    live.publish(calls=5)
    process_events()
    assert ui.live is not None
    ui.live.talk()
    assert windows[0].calls[-1] == "release"
    assert not live.called("talk")


def test_the_host_can_be_stopped_twice_before_any_window(ui: CompanionUi, windows: list[FakeWindows]) -> None:
    assert isinstance(ui.live, LiveHost)
    ui.live.stop()
    ui.live.stop()
    assert not windows


def test_nothing_of_qt_quick_is_loaded_with_the_app() -> None:
    code = "import sys, app.companion.ui.app; sys.exit('PySide6.QtQuick' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], check=False, timeout=60).returncode == 0


@pytest.mark.parametrize(
    ("engine", "welcomed", "opens"), [("light", False, True), ("wsl2", True, True), ("wsl2", False, False)]
)
def test_who_already_used_it_finds_the_window_they_know(
    ui: CompanionUi, fake: FakeController, windows: list[FakeWindows], engine: EngineMode, welcomed: bool, opens: bool
) -> None:
    settings = fake.settings()
    fake.set_settings(replace(settings, engine_mode=engine, live=replace(settings.live, welcomed=welcomed)))
    assert ui.tray is not None and ui.tray.panel_action is not None
    ui.tray.menu.aboutToShow.emit()
    assert ui.tray.panel_action.isVisible() is opens  # the other way to the window of the transcriptions

    ui.show_main()

    assert ui.status_window.isVisible() is not opens
    assert bool(windows) is opens
    ui.talk_live()  # it is always there for who asks
    assert windows
