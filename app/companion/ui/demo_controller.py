"""`FakeController`: a `CompanionController` without engine, hotkeys or I/O.

Used by the UI tests and by `python -m app.companion.main --demo`, so the UI can
be built, tested and shown before (and independently of) the real controller.
Like the real one, it publishes from whatever thread changes the state (the
autoplay thread in demo mode), so the demo also exercises the Qt thread hop.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any

from app.companion.assistant.contract import (
    AssistantListener,
    AssistantSnapshot,
    ChatMessage,
)
from app.companion.contract import (
    AssistantSettings,
    AssistantVoiceSource,
    CompanionSettings,
    CompanionSnapshot,
    CueName,
    CueSettings,
    FlowEntry,
    HotkeyBinding,
    HotkeyCheck,
    Notification,
    NotificationListener,
    RecentItem,
    SnapshotListener,
    TtsProbe,
    Unsubscribe,
)
from app.companion.live.contract import (
    DictationListener,
    DictationNews,
    LiveListener,
    LiveService,
    LiveSnapshot,
    LiveSound,
    NameOf,
    SoundListener,
)
from app.companion.ui.chords import normalize_chord
from app.i18n import _
from app.protocol.models import ResultKind, ResultRecord, SttCheckReport, SttDevice, SttModeStatus
from app.protocol.tts_provider import Voice

DEMO_FLOWS = (
    FlowEntry(name="clipboard", kind="clipboard", engine_chord="ctrl+alt+v"),
    FlowEntry(name="claude_chat", kind="claude_chat", engine_chord="ctrl+alt+a"),
)
DEMO_INSTANCE = "demo-instance"
# Simulated user content (what a person dictated), not UI text.
_SAMPLE_TEXTS = (
    "Remind me to send the quarterly report to the finance team on Friday.",
    "The build is green again after the cache fix.",
    "Let's meet at three to review the onboarding flow.",
)


@dataclass(frozen=True)
class _Step:
    delay: float
    changes: dict[str, Any]
    notification: Notification | None = None


def _record(seq: int, text: str, kind: ResultKind = "transcript", delivery: str = "delivered") -> ResultRecord:
    return ResultRecord(
        result_seq=seq,
        op_seq=seq,
        kind=kind,
        flow="claude_chat" if kind == "ai_response" else "clipboard",
        text=text,
        final=True,
        created_ts=0.0,
        age_s=0.0,
        delivery="pending" if delivery == "pending" else "delivered",
    )


def _stt_status(ready: bool) -> SttModeStatus:
    return {"ready": ready, "supported": True, "detail": "demo", "download_mb": 0 if ready else 4300}


class FakeAssistantService:
    """An `AssistantService` without a process: records every command in `calls`; tests steer
    it with `publish`. Sending a prompt appends the user's message and, in demo mode, a canned
    reply."""

    def __init__(self, *, reply: bool = False) -> None:
        self._lock = threading.Lock()
        self._snapshot = AssistantSnapshot()
        self._listeners: list[AssistantListener] = []
        self._reply = reply
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    def publish(self, **changes: object) -> AssistantSnapshot:
        with self._lock:
            self._snapshot = replace(self._snapshot, rev=self._snapshot.rev + 1, **changes)  # type: ignore[arg-type]
            snapshot = self._snapshot
            listeners = list(self._listeners)
        for listener in listeners:
            listener(snapshot)
        return snapshot

    def _call(self, name: str, *args: object) -> None:
        with self._lock:
            self.calls.append((name, args))

    def called(self, name: str) -> list[tuple[object, ...]]:
        with self._lock:
            return [args for call, args in self.calls if call == name]

    def snapshot(self) -> AssistantSnapshot:
        with self._lock:
            return self._snapshot

    def subscribe(self, listener: AssistantListener) -> Unsubscribe:
        with self._lock:
            self._listeners.append(listener)
            snapshot = self._snapshot
        listener(snapshot)

        def remove() -> None:
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)

        return remove

    def start(self) -> None:
        self._call("start")

    def stop(self) -> None:
        self._call("stop")

    def apply_settings(self, settings: AssistantSettings) -> None:
        self._call("apply_settings", settings)
        state = "off" if settings.mode == "off" else "ready"
        self.publish(state=state, error=None)

    def send(self, text: str) -> None:
        self._call("send", text)
        messages = (*self.snapshot().messages, ChatMessage("user", text))
        self.publish(messages=messages, state="busy")
        if self._reply:
            timer = threading.Timer(1.0, self._answer)
            timer.daemon = True
            timer.start()

    def _answer(self) -> None:
        messages = (*self.snapshot().messages, ChatMessage("assistant", _("This is a demo answer.")))
        self.publish(messages=messages, state="ready")

    def restart(self) -> None:
        self._call("restart")
        self.publish(state="ready", error=None)

    def follow_assistant(self) -> None:
        self._call("follow_assistant")
        self.publish(followed_title="", direct_title="")

    def back_to_assistant(self) -> None:
        self._call("back_to_assistant")
        self.publish(followed_title="", direct_title="")

    def show_window(self) -> None:
        self._call("show_window")
        self.publish(window_requests=self.snapshot().window_requests + 1)

    def hear_ready(self) -> None:
        self._call("hear_ready")
        self.publish(inbox=())

    def clear_inbox(self) -> None:
        self._call("clear_inbox")
        self.publish(inbox=())

    def refresh_context(self) -> None:
        self._call("refresh_context")

    def check_profile(self) -> None:
        self._call("check_profile")

    def import_profile(self, path: str) -> None:
        self._call("import_profile", path)

    def export_profile(self, path: str) -> None:
        self._call("export_profile", path)

    def use_default_profile(self) -> None:
        self._call("use_default_profile")


class FakeLiveService:
    """A `LiveService` without engine or microphone: records every command in `calls`; tests steer
    it with `publish`, `show`, `sound` and `dictation`."""

    def __init__(self, snapshot: LiveSnapshot | None = None) -> None:
        self._lock = threading.Lock()
        self._snapshot = snapshot or LiveSnapshot(name="Ruby")
        self._listeners: list[LiveListener] = []
        self._sound_listeners: list[SoundListener] = []
        self._dictation_listeners: list[DictationListener] = []
        self._dictations = 0
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    def publish(self, **changes: object) -> LiveSnapshot:
        with self._lock:
            self._snapshot = replace(self._snapshot, **changes)  # type: ignore[arg-type]
            snapshot = self._snapshot
            listeners = list(self._listeners)
        for listener in listeners:
            listener(snapshot)
        return snapshot

    def show(self, **changes: object) -> LiveSnapshot:
        """Publish with `changes` in the view."""
        return self.publish(view=replace(self.snapshot().view, **changes))  # type: ignore[arg-type]

    def sound(self, event: LiveSound) -> None:
        for listener in list(self._sound_listeners):
            listener(event)

    def dictation(self, news: DictationNews) -> None:
        for listener in list(self._dictation_listeners):
            listener(news)

    def _call(self, name: str, *args: object) -> None:
        with self._lock:
            self.calls.append((name, args))

    def called(self, name: str) -> list[tuple[object, ...]]:
        with self._lock:
            return [args for call, args in self.calls if call == name]

    def snapshot(self) -> LiveSnapshot:
        with self._lock:
            return self._snapshot

    def subscribe(self, listener: LiveListener) -> Unsubscribe:
        self._listeners.append(listener)
        listener(self.snapshot())
        return lambda: self._listeners.remove(listener)

    def subscribe_sound(self, listener: SoundListener) -> Unsubscribe:
        self._sound_listeners.append(listener)
        return lambda: self._sound_listeners.remove(listener)

    def start(self) -> None:
        self._call("start")

    def stop(self) -> None:
        self._call("stop")

    def apply_settings(self) -> None:
        self._call("apply_settings")

    def undo_change(self) -> None:
        self._call("undo_change")

    def talk(self) -> None:
        self._call("talk")

    def rest(self) -> None:
        self._call("rest")

    def hush(self) -> None:
        self._call("hush")

    def mute(self, muted: bool) -> None:
        self._call("mute", muted)

    def hold(self, held: bool) -> None:
        self._call("hold", held)

    def write(self, text: str) -> None:
        self._call("write", text)

    def clear(self) -> None:
        self._call("clear")

    def remove_note(self, note: int) -> None:
        self._call("remove_note", note)

    def decide(self, task: int, allowed: bool) -> None:
        self._call("decide", task, allowed)

    def cancel_task(self, task: int) -> None:
        self._call("cancel_task", task)

    def dictate(self) -> int:
        self._call("dictate")
        with self._lock:
            self._dictations += 1
            return self._dictations

    def finish_dictation(self, dictation: int) -> None:
        self._call("finish_dictation", dictation)

    def cancel_dictation(self, dictation: int) -> None:
        self._call("cancel_dictation", dictation)

    def subscribe_dictation(self, listener: DictationListener) -> Unsubscribe:
        self._dictation_listeners.append(listener)
        return lambda: self._dictation_listeners.remove(listener)

    def install_models(self) -> None:
        self._call("install_models")

    def cancel_install(self) -> None:
        self._call("cancel_install")

    def find_devices(self) -> None:
        self._call("find_devices")

    def try_microphone(self, on: bool) -> None:
        self._call("try_microphone", on)

    def try_voice(self, whose: NameOf = "companion") -> None:
        self._call("try_voice", whose)

    def say(self, text: str) -> None:
        self._call("say", text)

    def record_phrase(self) -> None:
        self._call("record_phrase")

    def next_take(self) -> None:
        self._call("next_take")

    def save_phrase(self, name: str) -> None:
        self._call("save_phrase", name)

    def cancel_recording(self) -> None:
        self._call("cancel_recording")

    def rename_phrase(self, phrase: str, name: str) -> None:
        self._call("rename_phrase", phrase, name)

    def remove_phrase(self, phrase: str) -> None:
        self._call("remove_phrase", phrase)


class FakeController:
    """Records every command in `calls`; tests steer it with `publish`, `notify`,
    `apply_errors` and `hotkey_results`. `autoplay=True` cycles through every tray
    state on a background thread (demo mode)."""

    def __init__(
        self,
        *,
        settings: CompanionSettings | None = None,
        flows: tuple[FlowEntry, ...] = DEMO_FLOWS,
        autoplay: bool = False,
        step_scale: float = 1.0,
        live: LiveService | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._settings = settings or CompanionSettings(
            engine_mode="wsl2",  # the demo shows the large engine, with everything it has
            client_key="demo",
            wsl_distro="ai-lab",
            engine_dir="ai-lab/voice-mate",
            # The demo shows the assistant's screen; the tests start with it off.
            assistant=AssistantSettings(mode="own_session" if autoplay else "off"),
        )
        self._snapshot = CompanionSnapshot(flows=flows, instance=DEMO_INSTANCE)
        self._listeners: list[SnapshotListener] = []
        self._notification_listeners: list[NotificationListener] = []
        self._recent: list[RecentItem] = [
            RecentItem(DEMO_INSTANCE, _record(seq, text)) for seq, text in enumerate(reversed(_SAMPLE_TEXTS), 1)
        ][::-1]
        self._pending: list[RecentItem] = []
        self._next_seq = len(self._recent) + 1
        self._autoplay = autoplay
        self._step_scale = step_scale
        self._stop = threading.Event()
        self.assistant_service = FakeAssistantService(reply=autoplay)
        self.live_service = live
        self.calls: list[tuple[str, tuple[object, ...]]] = []
        self.apply_errors: list[str] = []
        self.hotkey_results: dict[str, HotkeyCheck] = {}
        self.quit_delay = 0.0
        # Both modes installed by default; tests remove one to exercise the install flow.
        self.stt_report: SttCheckReport = {"cpu": _stt_status(True), "gpu": _stt_status(True)}
        self.stt_install_ok = True
        # What the provider answers to the voice list and the test (a provider with two voices).
        self.tts_probe = TtsProbe(
            True,
            "Connected to Demo provider. Voices found: 2.",
            "Demo provider",
            (Voice("a", "Anna"), Voice("b", "Ben")),
        )
        # What the engine's own voice (`/tts`) answers for the Assistant tab.
        self.assistant_voice_probe = TtsProbe(
            True,
            "The engine speaks with Kokoro. Voices found: 3.",
            "Kokoro",
            (
                Voice("pf_dora", "Dora (pf_dora)", default=True),
                Voice("pm_alex", "Alex (pm_alex)"),
                Voice("pm_santa", "Santa (pm_santa)"),
            ),
        )

    # ----------------------------------------------------------------- test hooks

    def publish(self, **changes: object) -> CompanionSnapshot:
        """Publish a new snapshot with `changes` (rev + 1) to every listener, in this thread."""
        with self._lock:
            self._snapshot = replace(self._snapshot, rev=self._snapshot.rev + 1, **changes)  # type: ignore[arg-type]
            snapshot = self._snapshot
            listeners = list(self._listeners)
        for listener in listeners:
            listener(snapshot)
        return snapshot

    def notify(self, notification: Notification) -> None:
        with self._lock:
            listeners = list(self._notification_listeners)
        for listener in listeners:
            listener(notification)

    def add_pending(self, text: str) -> RecentItem:
        with self._lock:
            item = RecentItem(DEMO_INSTANCE, _record(self._next_seq, text, delivery="pending"))
            self._next_seq += 1
            self._pending.append(item)
            count = len(self._pending)
        self.publish(pending_unacked=count)
        return item

    def _call(self, name: str, *args: object) -> None:
        with self._lock:
            self.calls.append((name, args))

    def called(self, name: str) -> list[tuple[object, ...]]:
        with self._lock:
            return [args for call, args in self.calls if call == name]

    # ----------------------------------------------------------------- protocol

    def start(self) -> None:
        self._call("start")
        if self._autoplay:
            self.assistant_service.publish(
                state="ready",
                messages=(ChatMessage("assistant", _("Hello! What would you like to pick up today?")),),
            )
            self.notify(
                Notification(
                    "info",
                    _("VoiceMate demo"),
                    _("Nothing is recorded: the states change by themselves."),
                    "show_status",
                )
            )
            threading.Thread(target=self._autoplay_loop, name="fake-controller-demo", daemon=True).start()
        else:
            self.publish(tray_state="idle", supervisor="healthy", engine_ready=True, audio="ok", mic_count=1)

    def snapshot(self) -> CompanionSnapshot:
        with self._lock:
            return self._snapshot

    def subscribe(self, listener: SnapshotListener) -> Unsubscribe:
        with self._lock:
            self._listeners.append(listener)
            snapshot = self._snapshot
        listener(snapshot)
        return lambda: self._remove(self._listeners, listener)

    def subscribe_notifications(self, listener: NotificationListener) -> Unsubscribe:
        with self._lock:
            self._notification_listeners.append(listener)
        return lambda: self._remove(self._notification_listeners, listener)

    def _remove[L](self, listeners: list[L], listener: L) -> None:
        with self._lock:
            if listener in listeners:
                listeners.remove(listener)

    def toggle(self, flow: str) -> None:
        self._call("toggle", flow)
        state = self.snapshot().tray_state
        if state == "recording":
            self.publish(tray_state="transcribing", flow=flow, recording_since=None)
            self._later(1.5, lambda: self._finish(flow))
        elif state in ("idle", "ready", "warning"):
            self.publish(tray_state="recording", flow=flow, recording_since=time.time())

    def talk(self) -> None:
        self._call("talk")
        state = self.snapshot().tray_state
        if state == "recording":
            self.publish(tray_state="transcribing", recording_since=None)
            self._later(1.5, lambda: self._finish("clipboard"))
        elif state in ("idle", "ready", "warning"):
            self.publish(tray_state="recording", flow="clipboard", recording_since=time.time())

    def cancel(self) -> None:
        self._call("cancel")
        self.publish(tray_state="idle", flow=None, recording_since=None)

    def restart_engine(self) -> None:
        self._call("restart_engine")
        self.publish(tray_state="restarting", supervisor="restarting", engine_ready=False, restarts=0)
        self._later(2.0, self._healthy)

    def restart_wsl(self) -> None:
        self._call("restart_wsl")
        self.publish(tray_state="restarting", supervisor="restarting", engine_ready=False, pending_wsl_restart=False)
        self._later(3.0, self._healthy)

    def answer_wsl_restart(self, approved: bool) -> None:
        self._call("answer_wsl_restart", approved)
        self.publish(pending_wsl_restart=False)
        if approved:
            self.restart_wsl()

    def quit(self, on_done: Callable[[], None]) -> None:
        self._call("quit")
        self._stop.set()
        self.assistant_service.stop()

        def finish() -> None:
            if self.quit_delay:
                time.sleep(self.quit_delay)
            self.publish(tray_state="stopped", supervisor="stopped", engine_ready=False)
            on_done()

        threading.Thread(target=finish, name="fake-controller-quit", daemon=True).start()

    def settings(self) -> CompanionSettings:
        with self._lock:
            return self._settings

    def apply_settings(self, settings: CompanionSettings) -> list[str]:
        """Like the core: invalid chords (an empty one included) are refused, and what is
        saved is normalized (canonical chords, no "~/" in the engine folder)."""
        self._call("apply_settings", settings)
        if self.apply_errors:
            return list(self.apply_errors)
        invalid = [binding.chord for binding in settings.hotkeys if normalize_chord(binding.chord) is None]
        if invalid:
            return [_("{hotkey} is not a valid hotkey.").format(hotkey=chord) for chord in invalid]
        hotkeys = tuple(HotkeyBinding(b.flow, normalize_chord(b.chord) or b.chord) for b in settings.hotkeys)
        engine_dir = settings.engine_dir.strip().removeprefix("~/")
        self.set_settings(replace(settings, hotkeys=hotkeys, engine_dir=engine_dir))
        self.assistant_service.apply_settings(settings.assistant)
        return []

    def set_settings(self, settings: CompanionSettings) -> None:
        """Test hook: the core changing its settings on its own (e.g. a detected engine_dir)."""
        with self._lock:
            self._settings = settings
        self.publish()

    def check_hotkey(self, chord: str, flow: str) -> HotkeyCheck:
        self._call("check_hotkey", chord, flow)
        if chord in self.hotkey_results:
            return self.hotkey_results[chord]
        if self.snapshot().hotkeys_owned_by_engine:
            return "engine_owned"
        normalized = normalize_chord(chord)
        if normalized is None:
            return "invalid"
        for binding in self.settings().hotkeys:
            if binding.flow != flow and normalize_chord(binding.chord) == normalized:
                return "duplicate"
        return "ok"

    def suspend_hotkeys(self, suspended: bool) -> None:
        self._call("suspend_hotkeys", suspended)
        self.publish(hotkeys_suspended=suspended)

    def preview_cue(self, cue: CueName, settings: CueSettings, master_volume: float) -> None:
        self._call("preview_cue", cue, settings, master_volume)

    def recent_results(self) -> list[RecentItem]:
        with self._lock:
            return list(self._recent)

    def pending_results(self) -> list[RecentItem]:
        with self._lock:
            return list(self._pending)

    def copy_result(self, instance: str, result_seq: int) -> None:
        self._call("copy_result", instance, result_seq)
        with self._lock:
            self._pending = [
                item for item in self._pending if (item.instance, item.record["result_seq"]) != (instance, result_seq)
            ]
            count = len(self._pending)
        self.publish(pending_unacked=count)

    def clear_pending(self, keys: Sequence[tuple[str, int]]) -> None:
        chosen = set(keys)
        self._call("clear_pending", tuple(keys))
        with self._lock:
            self._pending = [item for item in self._pending if (item.instance, item.record["result_seq"]) not in chosen]
            count = len(self._pending)
        self.publish(pending_unacked=count)

    def live(self) -> LiveService | None:
        return self.live_service

    def assistant(self) -> FakeAssistantService:
        return self.assistant_service

    def open_logs(self) -> None:
        self._call("open_logs")

    def check_stt(self, settings: CompanionSettings) -> SttCheckReport | None:
        self._call("check_stt", settings.stt_mode)
        return self.stt_report

    def install_stt(self, settings: CompanionSettings, mode: SttDevice, on_line: Callable[[str], None]) -> bool:
        self._call("install_stt", mode)
        for line in ("[stt] Installing...", "[stt] Downloading the model..."):
            on_line(line)
        self.stt_report[mode]["ready"] = self.stt_install_ok
        return self.stt_install_ok

    def tts_voices(self, settings: CompanionSettings) -> TtsProbe:
        self._call("tts_voices", settings.tts_url)
        return self.tts_probe

    def test_tts(self, settings: CompanionSettings) -> TtsProbe:
        self._call("test_tts", settings.tts_voice)
        return self.tts_probe

    def assistant_voices(self, source: AssistantVoiceSource | None = None) -> TtsProbe:
        self._call("assistant_voices", source)
        return self.assistant_voice_probe

    def test_assistant_voice(self, voice: str, source: AssistantVoiceSource | None = None) -> TtsProbe:
        self._call("test_assistant_voice", voice, source)
        return self.assistant_voice_probe

    # ----------------------------------------------------------------- demo mode

    def _later(self, delay: float, action: Callable[[], None]) -> None:
        if not self._autoplay:
            return
        timer = threading.Timer(delay * self._step_scale, action)
        timer.daemon = True
        timer.start()

    def _healthy(self) -> None:
        self.publish(tray_state="idle", supervisor="healthy", engine_ready=True, audio="ok", mic_count=1)

    def _finish(self, flow: str) -> None:
        kind: ResultKind = "ai_response" if flow == "claude_chat" else "transcript"
        text = _SAMPLE_TEXTS[self._next_seq % len(_SAMPLE_TEXTS)]
        with self._lock:
            self._recent.insert(0, RecentItem(DEMO_INSTANCE, _record(self._next_seq, text, kind)))
            del self._recent[10:]
            self._next_seq += 1
        self.publish(tray_state="ready", last_text_snippet=text, flow=None, outcome="copied")
        self._later(3.0, self._back_to_idle)

    def _back_to_idle(self) -> None:
        self.publish(tray_state="idle")

    def _script(self) -> list[_Step]:
        claude = "claude_chat"
        return [
            _Step(0.0, {"tray_state": "starting", "supervisor": "starting"}),
            _Step(2.5, {"tray_state": "idle", "supervisor": "healthy", "engine_ready": True, "audio": "ok"}),
            _Step(3.0, {"tray_state": "recording", "flow": "clipboard", "recording_since": 0.0, "outcome": ""}),
            _Step(4.0, {"tray_state": "transcribing", "recording_since": None}),
            _Step(
                2.0,
                {"tray_state": "ready", "last_text_snippet": _SAMPLE_TEXTS[0], "flow": None, "outcome": "copied"},
            ),
            _Step(3.0, {"tray_state": "idle"}),
            _Step(2.0, {"tray_state": "recording", "flow": claude, "recording_since": 0.0, "outcome": ""}),
            _Step(3.0, {"tray_state": "transcribing", "recording_since": None}),
            _Step(1.5, {"tray_state": "thinking"}),
            _Step(2.5, {"tray_state": "speaking"}),
            _Step(2.5, {"tray_state": "ready", "last_text_snippet": _SAMPLE_TEXTS[2], "flow": None}),
            _Step(
                3.0,
                {"tray_state": "warning", "audio": "down", "pending_wsl_restart": True},
                Notification(
                    "warning",
                    _("WSL audio stopped"),
                    _("Restart WSL to bring the microphone back."),
                    "show_status",
                ),
            ),
            _Step(5.0, {"tray_state": "restarting", "supervisor": "restarting", "engine_ready": False, "restarts": 2}),
            _Step(3.0, {"tray_state": "error", "supervisor": "failed", "pending_wsl_restart": False}),
            _Step(4.0, {"tray_state": "idle", "supervisor": "healthy", "engine_ready": True, "audio": "ok"}),
        ]

    def _autoplay_loop(self) -> None:
        self.add_pending(_SAMPLE_TEXTS[1])
        while not self._stop.is_set():
            for step in self._script():
                if self._stop.wait(step.delay * self._step_scale):
                    return
                changes = dict(step.changes)
                if changes.get("recording_since") == 0.0:
                    changes["recording_since"] = time.time()
                self.publish(**changes)
                if step.notification is not None:
                    self.notify(step.notification)
