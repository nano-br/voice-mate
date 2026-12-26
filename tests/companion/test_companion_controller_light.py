"""Dictation inside the controller in the engine mode "light": no daemon, no network, no WSL."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from companion_core_fakes import ControllerKit, FakeDaemon, FakeDesktopParts, use_english, wait_until

from app.companion.contract import (
    AssistantVoiceSource,
    CompanionSettings,
    CompanionSnapshot,
    HotkeyBinding,
    Notification,
)
from app.companion.controller import CompanionControllerImpl, default_backend
from app.companion.live.contract import DictationLost
from app.companion.live.light_daemon import LightDaemon
from app.companion.supervisor.backend import ExternalBackend
from app.companion.ui.demo_controller import FakeLiveService
from app.protocol.live import DictationEnded, DictationOpened
from app.protocol.tts_provider import ProviderInfo, Voice

LIGHT = CompanionSettings(
    engine_mode="light",
    client_key="test-client-key-0001",
    hotkeys=(HotkeyBinding("clipboard", "ctrl+alt+shift+f23"), HotkeyBinding("claude_chat", "ctrl+alt+shift+f22")),
)


@pytest.fixture(autouse=True)
def english(monkeypatch: pytest.MonkeyPatch) -> None:
    use_english(monkeypatch)


@pytest.fixture
def make_controller(tmp_path: Path) -> Iterator[ControllerKit]:
    kit = ControllerKit(tmp_path)
    yield kit
    kit.close()


@pytest.fixture
def live() -> FakeLiveService:
    return FakeLiveService()


def _ready(controller: CompanionControllerImpl) -> None:
    assert wait_until(lambda: controller.snapshot().supervisor == "healthy")
    assert wait_until(lambda: controller._poller.session() is not None)


def _quit(controller: CompanionControllerImpl) -> None:
    done = threading.Event()
    controller.quit(done.set)
    assert done.wait(6.0)


def _start(
    make_controller: ControllerKit, live: FakeLiveService
) -> tuple[CompanionControllerImpl, FakeDesktopParts, list[Notification]]:
    controller, parts, _backend = make_controller(settings=LIGHT, live=live)
    notices: list[Notification] = []
    controller.subscribe_notifications(notices.append)
    controller.start()
    _ready(controller)
    assert parts.hotkeys is not None
    hotkeys = parts.hotkeys
    assert wait_until(lambda: "clipboard" in hotkeys.held and "claude_chat" not in hotkeys.held)
    return controller, parts, notices


def _press(parts: FakeDesktopParts) -> None:
    assert parts.hotkeys is not None
    parts.hotkeys.press("clipboard")


def test_the_hotkey_dictates_and_the_text_reaches_the_clipboard(
    make_controller: ControllerKit, live: FakeLiveService
) -> None:
    controller, parts, notices = _start(make_controller, live)
    assert isinstance(controller._client, LightDaemon)
    _press(parts)
    assert wait_until(lambda: controller.snapshot().tray_state == "recording")
    assert wait_until(lambda: live.called("hold") == [(True,)])
    live.dictation(DictationOpened(1))
    _press(parts)
    assert wait_until(lambda: live.called("finish_dictation") == [(1,)])
    live.dictation(DictationEnded(1, "hello from the light engine", 2.0, 100))
    assert wait_until(lambda: parts.clipboard.texts == ["hello from the light engine"])
    assert wait_until(lambda: controller.snapshot().tray_state not in ("recording", "transcribing"))
    assert not [n for n in notices if n.level == "error"]
    _quit(controller)


def test_a_microphone_that_does_not_open_is_told(make_controller: ControllerKit, live: FakeLiveService) -> None:
    controller, parts, notices = _start(make_controller, live)
    _press(parts)
    assert wait_until(lambda: live.called("dictate"))
    live.dictation(DictationLost(1, "microphone", "denied"))
    assert wait_until(lambda: any(n.title == "Microphone unavailable" for n in notices))


def test_missing_models_are_not_an_error(make_controller: ControllerKit, live: FakeLiveService) -> None:
    controller, parts, notices = _start(make_controller, live)
    _press(parts)
    assert wait_until(lambda: controller.snapshot().tray_state == "recording")
    live.dictation(DictationLost(1, "models"))
    assert wait_until(lambda: controller.snapshot().tray_state != "recording")
    assert not [n for n in notices if n.level in ("warning", "error")]


def test_cancel(make_controller: ControllerKit, live: FakeLiveService) -> None:
    controller, parts, _notices = _start(make_controller, live)
    _press(parts)
    assert wait_until(lambda: controller.snapshot().tray_state == "recording")
    controller.cancel()
    assert wait_until(lambda: live.called("cancel_dictation") == [(1,)])
    assert wait_until(lambda: controller.snapshot().tray_state != "recording")
    assert not parts.clipboard.texts


def test_quitting_in_the_middle_of_a_dictation(make_controller: ControllerKit, live: FakeLiveService) -> None:
    controller, parts, _notices = _start(make_controller, live)
    _press(parts)
    assert wait_until(lambda: live.called("dictate"))
    _quit(controller)
    assert live.called("stop") and live.called("cancel_dictation") == [(1,)]
    assert not live._dictation_listeners


def test_from_wsl_to_light_and_back(make_controller: ControllerKit, live: FakeLiveService) -> None:
    daemon = FakeDaemon().start()
    try:
        controller, _parts, _backend = make_controller(daemon, live=live)
        controller.start()
        _ready(controller)
        wsl = controller.settings()
        assert controller.apply_settings(replace(wsl, engine_mode="light")) == []
        assert wait_until(lambda: isinstance(controller._client, LightDaemon))
        _ready(controller)
        assert wait_until(lambda: len(live.called("apply_settings")) == 1)
        controller.toggle("clipboard")
        assert wait_until(lambda: live.called("dictate"))
        assert controller.apply_settings(replace(controller.settings(), dictation_language="es")) == []
        assert wait_until(lambda: len(live.called("apply_settings")) == 2)
        assert not live.called("cancel_dictation")  # the language does not restart the light engine
        assert controller.apply_settings(replace(controller.settings(), engine_mode="wsl2")) == []
        assert wait_until(lambda: live.called("cancel_dictation") == [(1,)])
        assert wait_until(lambda: not live._dictation_listeners)
        _ready(controller)
        assert not isinstance(controller._client, LightDaemon)
    finally:
        daemon.stop()


def test_light_needs_nothing_outside(tmp_path: Path) -> None:
    assert isinstance(default_backend(LIGHT, tmp_path), ExternalBackend)


@pytest.mark.parametrize("source", ["auto", "engine"])
def test_the_assistant_only_writes(
    make_controller: ControllerKit, live: FakeLiveService, monkeypatch: pytest.MonkeyPatch, source: AssistantVoiceSource
) -> None:
    said: list[str] = []
    monkeypatch.setattr("app.companion.controller.say", lambda text, _language: said.append(text))
    settings = replace(LIGHT, assistant=replace(LIGHT.assistant, voice_source=source))
    controller, _parts, _backend = make_controller(settings=settings, live=live)
    reasons: list[str] = []
    controller._voice.on_unavailable(reasons.append)
    controller._voice.speak("r", "A reply.", final=True)
    controller._voice.notice("An answer is ready.", "en")
    assert wait_until(controller._voice._queue.empty)
    controller._voice.close()
    assert not said and not reasons
    probe = controller.assistant_voices()
    assert not probe.ok and "in writing" in probe.message


def test_who_chose_the_voices_of_windows_still_hears_them(
    make_controller: ControllerKit, live: FakeLiveService, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = replace(LIGHT, assistant=replace(LIGHT.assistant, voice_source="windows"))
    controller, _parts, _backend = make_controller(settings=settings, live=live)
    windows = ProviderInfo("Windows", (Voice("windows/maria", "Maria"),), 22050, ("pcm_s16le",), None, ())
    monkeypatch.setattr(controller, "_local_voice", SimpleNamespace(info=lambda: windows))
    assert not controller._only_writes()
    assert controller._voice_client() is controller._local_voice
    assert controller.assistant_voices().voices == windows.voices
    assert not controller.assistant_voices("auto").ok  # what the settings show before it is saved


def test_without_a_live_service_it_is_an_offline_engine(make_controller: ControllerKit) -> None:
    controller, _parts, _backend = make_controller(settings=LIGHT)
    controller.start()
    assert not controller._client.probe()
    _quit(controller)


def _outcomes(controller: CompanionControllerImpl) -> list[tuple[str, str]]:
    """What the strip of the dictation is told, without repetitions."""
    told: list[tuple[str, str]] = []

    def listen(snapshot: CompanionSnapshot) -> None:
        now = (snapshot.tray_state, snapshot.outcome)
        if not told or told[-1] != now:
            told.append(now)

    controller.subscribe(listen)
    return told


@pytest.mark.parametrize(
    ("text", "failures", "outcome"), [("one two", 0, "copied"), ("one two", 9, "not_copied"), ("", 0, "nothing")]
)
def test_what_became_of_a_dictation_is_told_once_it_is_known(
    make_controller: ControllerKit, live: FakeLiveService, text: str, failures: int, outcome: str
) -> None:
    controller, parts, _notices = _start(make_controller, live)
    parts.clipboard.fail_next = failures
    told = _outcomes(controller)
    _press(parts)
    assert wait_until(lambda: controller.snapshot().tray_state == "recording")
    live.dictation(DictationOpened(1))
    _press(parts)
    assert wait_until(lambda: live.called("finish_dictation") == [(1,)])
    live.dictation(DictationEnded(1, text, 2.0, 100))
    assert wait_until(lambda: controller.snapshot().outcome == outcome, timeout=8.0)

    after = [now for state, now in told[[state for state, _now in told].index("recording") :]]
    assert list(dict.fromkeys(after)) == (["", outcome] if not text else ["", "copying", outcome])
    _quit(controller)
