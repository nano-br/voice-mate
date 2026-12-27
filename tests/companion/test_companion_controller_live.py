"""The live conversation inside the controller: its hotkey, the microphone it shares, its end."""

from __future__ import annotations

import threading
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from companion_core_fakes import (
    FAST,
    ControllerKit,
    FakeBackend,
    FakeDaemon,
    FakeDesktopParts,
    use_english,
    wait_until,
)

from app.companion.contract import CompanionSettings, Notification
from app.companion.controller import CompanionControllerImpl, default_live
from app.companion.settings_store import SettingsStore
from app.companion.ui.demo_controller import FakeLiveService


@pytest.fixture(autouse=True)
def english(monkeypatch: pytest.MonkeyPatch) -> None:
    use_english(monkeypatch)


@pytest.fixture
def daemon() -> Iterator[FakeDaemon]:
    fake = FakeDaemon().start()
    yield fake
    fake.stop()


@pytest.fixture
def make_controller(tmp_path: Path) -> Iterator[ControllerKit]:
    kit = ControllerKit(tmp_path)
    yield kit
    kit.close()


@pytest.fixture
def live() -> FakeLiveService:
    return FakeLiveService()


def _quit(controller: CompanionControllerImpl) -> None:
    done = threading.Event()
    controller.quit(done.set)
    assert done.wait(6.0)


def test_it_starts_and_ends_with_the_app(
    make_controller: ControllerKit, daemon: FakeDaemon, live: FakeLiveService
) -> None:
    controller, _parts, _backend = make_controller(daemon, live=live)
    assert controller.live() is live
    assert not live.calls
    controller.start()
    assert wait_until(lambda: live.called("start"))
    _quit(controller)
    assert len(live.called("stop")) == 1


def test_the_talk_hotkey_silences_the_old_voice_and_opens_the_conversation(
    make_controller: ControllerKit, daemon: FakeDaemon, live: FakeLiveService, monkeypatch: pytest.MonkeyPatch
) -> None:
    controller, parts, _backend = make_controller(daemon, live=live)
    silenced: list[int] = []
    monkeypatch.setattr(controller._voice, "stop", lambda: silenced.append(1))
    controller.start()
    assert wait_until(lambda: parts.hotkeys is not None and "live_talk" in parts.hotkeys.held)
    assert parts.hotkeys is not None
    assert parts.hotkeys.held["live_talk"] == "ctrl+alt+m"
    parts.hotkeys.press("live_talk")
    assert live.called("talk") and silenced
    _quit(controller)
    controller._on_hotkey("live_talk")  # one that was on its way
    assert len(live.called("talk")) == 1


def test_without_a_conversation_its_hotkey_stays_free(make_controller: ControllerKit, daemon: FakeDaemon) -> None:
    controller, parts, _backend = make_controller(daemon)
    controller.start()
    assert wait_until(lambda: parts.hotkeys is not None and parts.hotkeys.held)
    assert parts.hotkeys is not None
    assert controller.live() is None
    assert "live_talk" not in parts.hotkeys.held


def test_what_is_dictated_is_not_for_the_conversation(
    make_controller: ControllerKit, daemon: FakeDaemon, live: FakeLiveService
) -> None:
    controller, _parts, _backend = make_controller(daemon, live=live)
    controller.start()
    assert wait_until(lambda: controller.snapshot().supervisor == "healthy" and bool(daemon.clients))
    assert wait_until(lambda: controller._poller.session() is not None)
    assert not live.called("hold")
    controller.toggle("clipboard")
    assert wait_until(lambda: live.called("hold") == [(True,)])
    daemon.go_live()
    controller.toggle("clipboard")  # what comes after it, writing it down, does not need the microphone
    assert wait_until(lambda: live.called("hold") == [(True,), (False,)])


def test_the_old_voice_and_its_questions_wait_for_the_conversation(
    make_controller: ControllerKit, daemon: FakeDaemon, live: FakeLiveService
) -> None:
    controller, _parts, _backend = make_controller(daemon, live=live)
    for phase, busy in (("off", False), ("asleep", False), ("attentive", True), ("speaking", True)):
        live.show(phase=phase)
        assert controller._microphone_open() is busy, phase
        assert controller._person_busy() is busy, phase


def test_it_hears_about_the_settings_that_are_its_own(
    make_controller: ControllerKit, daemon: FakeDaemon, live: FakeLiveService
) -> None:
    controller, _parts, _backend = make_controller(daemon, live=live)
    controller.start()

    def told() -> int:
        return len(live.called("apply_settings"))

    settings = controller.settings()
    assert controller.apply_settings(replace(settings, live=replace(settings.live, name="Amber"))) == []
    assert wait_until(lambda: told() == 1)
    assert controller.apply_settings(replace(controller.settings(), notify_level="all")) == []
    assert controller.apply_settings(replace(controller.settings(), language="es")) == []
    assert wait_until(lambda: told() == 2)


def test_it_only_exists_where_its_engine_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.platform", "linux")
    assert default_live(CompanionSettings) is None


@pytest.mark.parametrize("there", [True, False])
def test_who_already_dictates_is_told_once_that_they_can_talk(
    tmp_path: Path, daemon: FakeDaemon, live: FakeLiveService, there: bool
) -> None:
    path = tmp_path / "companion.toml"
    earlier = f'version = 1\nclient_key = "test-client-key-0001"\nengine_mode = "wsl2"\ndaemon_port = {daemon.port}\n'
    path.write_text(earlier, encoding="utf-8")

    def run() -> list[str]:
        parts = FakeDesktopParts()
        controller = CompanionControllerImpl(
            SettingsStore(path, platform="win32"),
            desktop_factory=parts.desktop,
            backend_factory=lambda _settings, _logs: FakeBackend(daemon=daemon),
            cues_dir=tmp_path / "cues",
            logs_dir=tmp_path / "logs",
            timings=FAST,
            live_factory=lambda _settings, _apply: live if there else None,
        )
        notices: list[Notification] = []
        controller.subscribe_notifications(notices.append)
        controller.start()
        assert wait_until(lambda: controller._poller.session() is not None)
        assert wait_until(lambda: parts.hotkeys is not None and "clipboard" in parts.hotkeys.held)
        assert parts.hotkeys is not None
        assert "live_talk" not in parts.hotkeys.held  # a shortcut nobody asked for is not taken
        _quit(controller)
        return [notice.action for notice in notices if notice.title == "Now you can talk with VoiceMate"]

    assert run() == (["show_live"] if there else [])
    assert run() == []
