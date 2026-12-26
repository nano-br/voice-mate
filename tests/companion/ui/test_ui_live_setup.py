"""The settings of the live conversation and what has to be in place for them."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import Literal, cast

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtQml import QQmlPropertyMap  # noqa: E402

from app.companion.assistant.claude_code import ClaudeState, ClaudeStatus, install_script, sign_in_script  # noqa: E402
from app.companion.contract import HotkeyBinding  # noqa: E402
from app.companion.live.contract import CallPhrase, LiveModels, LiveView, StartedBy  # noqa: E402
from app.companion.live.wakewords import RecordingView  # noqa: E402
from app.companion.ui.app import CompanionUi  # noqa: E402
from app.companion.ui.demo_controller import FakeController, FakeLiveService  # noqa: E402
from app.companion.ui.live import setup as setup_py  # noqa: E402
from app.companion.ui.live.setup import Setup  # noqa: E402
from app.modelstore.downloader import Progress  # noqa: E402
from app.protocol.live import DevicesFound, Level, SpeechEnded, SpeechTrack  # noqa: E402

Events = Callable[..., bool]


class World:
    def __init__(self) -> None:
        self.claude = ClaudeStatus("ready", "max", "claude.exe")
        self.broken = False
        self.asked = 0
        self.scripts: list[str] = []

    def status(self) -> ClaudeStatus:
        self.asked += 1
        if self.broken:
            raise RuntimeError("no answer")
        return self.claude

    def terminal(self, script: str) -> None:
        if self.broken:
            raise OSError("no window")
        self.scripts.append(script)


@pytest.fixture
def live() -> FakeLiveService:
    return FakeLiveService()


@pytest.fixture
def world() -> World:
    return World()


@pytest.fixture
def setup(
    ui: CompanionUi, live: FakeLiveService, world: World, monkeypatch: pytest.MonkeyPatch, process_events: Events
) -> Iterator[Setup]:
    monkeypatch.setattr(setup_py, "SAVE_MS", 1)
    monkeypatch.setattr(setup_py, "CLAUDE_MS", 1)
    made = Setup(ui, live, status=world.status, terminal=world.terminal, browse=lambda _url: None)
    process_events()
    yield made
    made.detach()
    process_events()


def _values(setup: Setup) -> QQmlPropertyMap:
    return cast(QQmlPropertyMap, setup.property("values"))


def _write(setup: Setup, key: str, value: object) -> None:
    """As QML does."""
    _values(setup).insert(key, value)
    _values(setup).valueChanged.emit(key, value)


def _saved(fake: FakeController, live: FakeLiveService, process_events: Events) -> None:
    assert process_events(lambda: bool(live.called("apply_settings")))
    assert fake.called("apply_settings")


def test_several_changes_are_saved_together_with_their_types_each_in_its_place(
    setup: Setup, fake: FakeController, live: FakeLiveService, process_events: Events
) -> None:
    changes = {"voice": "beatriz-calm", "volume": 1, "name": "  Bia ", "person": " Sam ", "permission": "acceptEdits"}
    for key, value in {**changes, "interface": "es", "at_login": 1, "dictation_bar": "words"}.items():
        _write(setup, key, value)
    assert setup.live.voice == "beatriz-calm" and setup.live.name == "Bia"
    _saved(fake, live, process_events)
    assert len(fake.called("apply_settings")) == 1
    saved = fake.settings()
    assert (saved.live.voice, saved.live.volume, type(saved.live.volume)) == ("beatriz-calm", 1.0, float)
    assert (saved.live.name, saved.assistant.user_name, saved.assistant.permission_mode) == (
        "Bia",
        "Sam",
        "acceptEdits",
    )
    assert (saved.language, saved.start_at_login, saved.dictation_bar) == ("es", True, "words")


def test_the_language_changes_in_the_whole_interface_once_it_is_saved(
    setup: Setup, ui: CompanionUi, fake: FakeController, spoken: list[str], process_events: Events
) -> None:
    setup.speak("pt-BR")
    assert process_events(lambda: spoken == ["pt-BR"])
    assert fake.settings().language == "pt-BR"
    assert not ui.quitting


def test_what_is_being_saved_is_already_what_the_person_chose(
    setup: Setup, ui: CompanionUi, monkeypatch: pytest.MonkeyPatch
) -> None:
    queued: list[Callable[[], None]] = []
    monkeypatch.setattr(ui.bridge, "run_serial", queued.append)
    setup.put(name="Bia")
    setup.save()
    setup.put(voice="beatriz-calm")
    assert queued and ui.settings().live.name == ""
    assert (setup.live.name, setup.live.voice) == ("Bia", "beatriz-calm")


def test_what_could_not_be_saved_is_told_and_the_old_value_comes_back(
    setup: Setup, fake: FakeController, live: FakeLiveService, process_events: Events
) -> None:
    fake.apply_errors = ["The disk is full."]
    setup.put(voice="beatriz-calm")
    _saved(fake, live, process_events)
    assert setup.property("problem") == "The disk is full."
    assert _values(setup).value("voice") == "auto"
    assert not live.called("try_voice")


@pytest.mark.parametrize(
    ("changes", "phase", "tried"),
    [
        ({"voice": "beatriz-calm"}, "off", True),
        ({"voice_speed": 1.2}, "asleep", True),
        ({"voice_size": 1.1}, "off", True),
        ({"volume": 0.5}, "off", True),
        ({"output_device": "Box"}, "off", True),
        ({"voice": "beatriz-calm"}, "attentive", False),
        ({"patience": "quick"}, "off", False),
    ],
)
def test_the_voice_is_tried_after_what_changes_how_it_sounds_outside_a_conversation(
    setup: Setup,
    fake: FakeController,
    live: FakeLiveService,
    process_events: Events,
    changes: dict[str, object],
    phase: str,
    tried: bool,
) -> None:
    live.show(phase=phase)
    process_events()
    setup.put(**changes)
    _saved(fake, live, process_events)
    assert bool(live.called("try_voice")) is tried


def test_a_name_is_said_as_it_was_just_written(
    setup: Setup, fake: FakeController, live: FakeLiveService, process_events: Events
) -> None:
    setup.put(name="Mate", name_said="Meit")
    setup.sayName("companion")
    assert not live.called("try_voice")  # it would say the old one

    _saved(fake, live, process_events)
    assert fake.settings().live.name_said == "Meit"
    assert live.called("try_voice") == [("companion",)]

    setup.sayName("person")  # nothing to save
    assert live.called("try_voice") == [("companion",), ("person",)]


def test_a_name_is_not_said_when_only_an_older_change_was_kept(
    setup: Setup, live: FakeLiveService, monkeypatch: pytest.MonkeyPatch
) -> None:
    waiting: list[Callable[[], None]] = []
    monkeypatch.setattr(setup._shell.bridge, "run_serial", waiting.append)
    monkeypatch.setattr(setup._shell.bridge, "call_soon", lambda then: then())
    setup.put(patience="quick")
    setup.save()
    setup.put(name="Mate")
    setup.sayName("companion")

    waiting.pop(0)()
    assert not live.called("try_voice")  # it would say the old one
    waiting.pop(0)()
    assert live.called("try_voice") == [("companion",)]


def test_the_sound_page_borrows_the_microphone_and_gives_it_back(setup: Setup, live: FakeLiveService) -> None:
    setup.visit("sound")
    setup.visit("voice")
    assert live.called("find_devices") == [()]
    setup.visit("companion")
    assert live.called("try_microphone") == [(True,), (False,)]


def test_an_open_conversation_keeps_its_microphone_and_the_page_takes_it_when_it_ends(
    setup: Setup, live: FakeLiveService, process_events: Events
) -> None:
    live.show(phase="attentive")
    process_events()
    setup.visit("sound")
    assert not live.called("try_microphone")
    live.show(phase="off")
    assert process_events(lambda: live.called("try_microphone") == [(True,)])


def test_a_page_left_during_a_conversation_does_not_keep_the_microphone(
    setup: Setup, live: FakeLiveService, process_events: Events
) -> None:
    setup.visit("sound")
    live.show(phase="attentive")
    process_events()
    setup.visit("")
    assert live.called("try_microphone") == [(True,), (False,)]


def _speak(live: FakeLiveService, times: int, voice: float, process_events: Events) -> None:
    for _ in range(times):
        live.sound(Level(mic=0.5, voice=voice))
    process_events()


def test_it_heard_the_person_after_half_a_second_of_voice_that_is_not_its_own(
    setup: Setup, live: FakeLiveService, process_events: Events
) -> None:
    setup.visit("sound")
    _speak(live, 20, 0.6, process_events)
    live.sound(SpeechTrack(reply=1, piece=0, text="hi", at=0.0, seconds=1.0))
    _speak(live, 20, 0.9, process_events)
    assert setup.property("heardYou") is False
    live.sound(SpeechEnded(reply=1, how="finished", at=1.0))
    _speak(live, 8, 0.9, process_events)
    assert setup.property("heardYou") is False
    _speak(live, 3, 0.9, process_events)
    assert setup.property("heardYou") is True


def test_leaving_while_it_speaks_does_not_leave_it_deaf_for_the_next_visit(
    setup: Setup, live: FakeLiveService, process_events: Events
) -> None:
    setup.visit("sound")
    live.sound(SpeechTrack(reply=1, piece=0, text="hi", at=0.0, seconds=1.0))
    process_events()
    setup.visit("")
    live.sound(SpeechEnded(reply=1, how="finished", at=1.0))
    setup.visit("sound")
    _speak(live, 12, 0.9, process_events)
    assert setup.heard_you


@pytest.mark.parametrize("page", ["phrase", "call"])
def test_leaving_where_phrases_are_recorded_cancels_the_recording(
    setup: Setup, live: FakeLiveService, page: str
) -> None:
    setup.visit(page)
    assert not live.called("cancel_recording")
    setup.visit("companion")
    assert live.called("cancel_recording") == [()]


@pytest.mark.parametrize("state", ["missing", "signed_out"])
@pytest.mark.parametrize("page", ["conversation", "hello", "claude"])
def test_claude_is_asked_again_while_something_is_to_be_solved_and_the_page_is_there(
    setup: Setup, world: World, process_events: Events, state: ClaudeState, page: str
) -> None:
    world.claude = ClaudeStatus(state)
    setup.visit(page)
    assert process_events(lambda: world.asked >= 3)
    setup.visit("companion")
    process_events()
    asked = world.asked
    process_events()
    assert world.asked == asked and setup.claude_state == state


def test_a_status_that_fails_counts_as_unknown_and_is_not_asked_again(
    setup: Setup, world: World, process_events: Events
) -> None:
    world.broken = True
    setup.visit("claude")
    assert process_events(lambda: setup.claude_state == "unknown")
    process_events()
    assert world.asked == 1


@pytest.mark.parametrize("cli", ["", "C:/claude.exe"])
def test_solving_claude_opens_the_sign_in_or_the_installer(
    setup: Setup, world: World, process_events: Events, cli: str
) -> None:
    world.claude = ClaudeStatus("signed_out" if cli else "missing", cli=cli)
    setup.solveClaude()
    assert not world.scripts
    setup.visit("claude")
    assert process_events(lambda: bool(setup.claude_state))
    setup.solveClaude()
    assert world.scripts == [sign_in_script(cli) if cli else install_script()]
    world.broken = True
    setup.solveClaude()
    assert "terminal could not be opened" in str(setup.property("problem"))


@pytest.mark.parametrize(("side", "listing"), [("input", "microphones"), ("output", "loudspeakers")])
def test_the_devices_show_what_windows_uses_and_keep_a_chosen_one_that_is_gone(
    setup: Setup, live: FakeLiveService, process_events: Events, side: str, listing: str
) -> None:
    live.publish(devices=DevicesFound(inputs=("Mic",), outputs=("Box",), input="Mic", output="Box"))
    process_events()
    name = "Mic" if side == "input" else "Box"
    default = cast(list[dict[str, str]], setup.property(listing))[0]
    assert (default["value"], default["note"]) == ("", name)
    setup.put(**{f"{side}_device": "Old"})
    listed = cast(list[dict[str, str]], setup.property(listing))
    assert [option["value"] for option in listed] == ["", name, "Old"]
    assert listed[-1]["name"] == "Old (not connected)" and listed[0]["note"] == ""


def test_a_kept_phrase_is_wanted_and_a_bad_one_is_recorded_again(
    setup: Setup, live: FakeLiveService, fake: FakeController, process_events: Events
) -> None:
    setup.keepPhrase("Hey Ruby")
    assert live.called("save_phrase") == [("Hey Ruby",)]
    _saved(fake, live, process_events)
    assert fake.settings().live.wait_for_phrase
    live.publish(phrases=(CallPhrase("a", "One"), CallPhrase("b", "Two")))
    process_events()
    assert setup.waiting and setup.property("lastPhrase") == "Two"
    setup.recordAgain()
    assert live.called("remove_phrase") == [("b",)]
    assert live.called("record_phrase") == [()]


@pytest.mark.parametrize(("phase", "now"), [("closed", False), ("opening", True), ("paused", True)])
def test_it_knows_whether_a_phrase_is_being_recorded(
    setup: Setup, live: FakeLiveService, process_events: Events, phase: str, now: bool
) -> None:
    live.publish(recording=RecordingView(phase=phase))  # type: ignore[arg-type]
    process_events()
    assert setup.recording_now is now


def test_the_models_are_told_row_by_row_and_as_a_whole(
    setup: Setup, live: FakeLiveService, process_events: Events
) -> None:
    assert not setup.has_all
    progress = Progress("voice", 30_000_000, 120_000_000, 0.0, "downloading")
    live.publish(models=LiveModels(("core", "voice"), ("voice",), 90_000_000, progress))
    process_events()
    assert setup.has("core") and not setup.has("voice") and not setup.has("stt-zh")
    assert [(row["id"], row["here"]) for row in setup.models.rows] == [("core", True), ("voice", False)]
    assert (setup.property("share"), setup.property("downloadWords")) == (0.25, "30 of 120 MB")
    assert setup.property("needed") == "90 MB" and setup.property("complete") is False
    live.publish(models=LiveModels(("core",), ("core",), trouble="offline"))
    process_events()
    assert "no internet" in str(setup.property("downloadWords"))
    live.publish(models=LiveModels(("core",)))
    process_events()
    assert setup.property("complete") is True and setup.property("share") == 0.0


def _press(setup: Setup, key: Qt.Key, modifiers: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> None:
    setup.capture(True)
    setup.press(key.value, modifiers.value)


CTRL_ALT = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier


@pytest.mark.parametrize(
    ("check", "chord", "problem"), [("ok", "ctrl+alt+k", ""), ("in_use", "ctrl+alt+m", "Used by another app")]
)
def test_a_new_shortcut_is_checked_before_it_is_saved(
    setup: Setup, fake: FakeController, process_events: Events, check: str, chord: str, problem: str
) -> None:
    fake.hotkey_results["ctrl+alt+k"] = check  # type: ignore[assignment]
    fake.calls.clear()
    _press(setup, Qt.Key.Key_K, CTRL_ALT)
    assert process_events(lambda: len(fake.called("check_hotkey")) == 1 and setup.property("chordProblem") == problem)
    assert process_events(lambda: _values(setup).value("talk_hotkey") == chord)
    assert process_events(lambda: fake.called("suspend_hotkeys") == [(True,), (False,)])
    assert setup.property("capturing") is False


@pytest.mark.parametrize(("key", "chord"), [(Qt.Key.Key_Escape, "ctrl+alt+m"), (Qt.Key.Key_Backspace, "")])
def test_escape_leaves_the_shortcut_and_backspace_removes_it(setup: Setup, key: Qt.Key, chord: str) -> None:
    _press(setup, key)
    assert setup.property("capturing") is False
    assert _values(setup).value("talk_hotkey") == chord


def test_it_knows_the_shortcut_of_the_dictation(setup: Setup, fake: FakeController) -> None:
    assert setup.property("dictationShortcut") == "Ctrl+Alt+V"
    fake.set_settings(replace(fake.settings(), hotkeys=(HotkeyBinding("clipboard", "ctrl+shift+f9"),)))
    assert setup.property("dictationShortcut") == "Ctrl+Shift+F9"


@pytest.mark.parametrize(
    ("phase", "by", "opened"),
    [
        ("off", "person", ""),
        ("asleep", "phrase", ""),
        ("attentive", "person", "person"),
        ("hearing", "phrase", "phrase"),
        ("speaking", "", ""),  # for the interface
    ],
)
def test_it_tells_who_opened_the_conversation(
    setup: Setup, live: FakeLiveService, process_events: Events, phase: str, by: StartedBy | Literal[""], opened: str
) -> None:
    live.publish(view=LiveView(phase=phase, started_by=by))  # type: ignore[arg-type]
    process_events()
    assert setup.opened_by == opened


def test_detaching_saves_what_was_pending_and_stops_listening(
    setup: Setup, fake: FakeController, live: FakeLiveService, process_events: Events
) -> None:
    setup.visit("sound")
    setup.put(voice="beatriz-calm")
    setup.detach()
    _saved(fake, live, process_events)
    assert fake.settings().live.voice == "beatriz-calm"
    assert live.called("try_microphone") == [(True,), (False,)]
    live.publish(phrases=(CallPhrase("a", "One"),))
    process_events()
    assert not setup.phrases.rows
