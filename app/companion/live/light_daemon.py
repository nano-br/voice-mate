"""The daemon API inside this process, on top of the light engine: dictation without a graphics card.

It answers like app/daemon/server.py does, from a real `EventHub`, so the controller talks to it
as it talks to the large engine. A dictation of the live service is one operation here, named by
its number. Nothing goes through the network.

The lock of this class is held across the calls to the live service that change the state (they
only post to its thread) and while its news are handled, so news never overtake the state they
belong to. It is never held while an `/events` poll waits.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from typing import Final

from app.companion.client import (
    EVENTS_WAIT_S,
    HEALTH_TIMEOUT_S,
    PROBE_TIMEOUT_S,
    REQUEST_TIMEOUT_S,
    DaemonError,
)
from app.companion.live.contract import DictationLost, DictationNews, LiveService
from app.companion.version import companion_version
from app.daemon.hub import EventHub, InstanceMismatch, UnknownClient
from app.i18n import _
from app.protocol.live import DictationEnded, DictationOpened
from app.protocol.models import (
    API_VERSION,
    AckRequest,
    AckResponse,
    CancelRequest,
    CancelResponse,
    EventsResponse,
    FlowKind,
    HealthPayload,
    RegisterRequest,
    RegisterResponse,
    ResultsQuery,
    ResultsResponse,
    SessionState,
    ShutdownReason,
    TriggerAction,
    TriggerRequest,
    TriggerResponse,
)

log = logging.getLogger(__name__)

FLOW: Final = "clipboard"  # the only one: the light engine writes what was said, nothing else
_KIND: Final[FlowKind] = "clipboard"
TOO_SHORT_S: Final = 0.3  # a shorter dictation without text captured nothing
RESTART_DOWN_S: Final = 1.0  # for this long after a restart nothing answers, as a real daemon


def _offline() -> DaemonError:
    return DaemonError("offline", detail="the light engine is not there")


def _gone() -> DaemonError:
    return DaemonError("http", 410, {"error": "unknown client_id: register again"})


class LightDaemon:
    """An `EngineApi` (app/companion/client.py). Without a live service it is an offline engine."""

    def __init__(
        self,
        live: LiveService | None,
        *,
        language: Callable[[], str] = lambda: "auto",
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.host = ""
        self.port = 0
        self.auth_required = False
        self._live = live
        self._language = language
        self._clock = clock
        self._lock = threading.Lock()
        self._hub = EventHub()
        self._down_until = 0.0
        self._closed = False
        self._open: set[int] = set()  # dictations that still owe an end
        self._current: int | None = None  # the operation that is not idle
        self._recording = False  # whether `_current` listens (else its text is being written)
        self._unsubscribe = live.subscribe_dictation(self._on_news) if live is not None else None

    # --- token: there is none ----------------------------------------------------------------------

    def token(self) -> str | None:
        return None

    def invalidate_token(self) -> bool:
        return False

    # --- what the HTTP server would answer -----------------------------------------------------------

    def probe(self, timeout: float = PROBE_TIMEOUT_S) -> bool:
        return self._live is not None and not self._closed and self._clock() >= self._down_until

    def _require_up(self) -> None:
        if not self.probe():
            raise _offline()

    def health(self, timeout: float = HEALTH_TIMEOUT_S) -> HealthPayload:
        self._require_up()
        hub = self._hub
        return {
            "status": "ok",
            "api_version": API_VERSION,
            "version": companion_version(),
            "instance": hub.instance,
            "pid": os.getpid(),
            "uptime_s": hub.uptime_s,
            "ready": True,  # a missing model is found out by dictating: the companion offers it then
            "audio": "ok",
            "lang": self._language(),
            "platform": "windows",
            "trigger": "socket",
            "flows": [FLOW],
            "flow_info": [{"name": FLOW, "kind": _KIND, "hotkey": ""}],
            "tts": False,
            "auth": False,
            "stt": None,
        }

    def register(self, body: RegisterRequest) -> RegisterResponse:
        self._require_up()
        return self._hub.register(
            client_key=body.get("client_key", ""),
            name=body.get("name", ""),
            capabilities=body.get("capabilities", []),
            lease_s=body.get("lease_s"),
        )

    def unregister(self, client_id: str, timeout: float = REQUEST_TIMEOUT_S) -> None:
        self._require_up()
        try:
            self._hub.unregister(client_id)
        except UnknownClient:
            raise _gone() from None

    def events(self, client_id: str, instance: str, since: int, wait: int = EVENTS_WAIT_S) -> EventsResponse:
        """A long poll: `shutdown` and `close` end the wait at once."""
        self._require_up()
        try:
            return self._hub.poll(client_id, instance=instance, since=since, wait=max(0, min(EVENTS_WAIT_S, wait)))
        except UnknownClient:
            raise _gone() from None

    def trigger(self, body: TriggerRequest) -> TriggerResponse:
        self._require_up()
        flow = body.get("flow") or FLOW
        expect = body.get("expect", "toggle")
        if flow != FLOW:
            raise DaemonError("http", 404, {"error": f"unknown flow: {flow}", "flows": [FLOW]})
        with self._lock:
            live = self._live
            if live is None or self._closed:
                raise _offline()
            hub = self._hub
            client_id = body.get("client_id") or hub.register_plain()
            hub.touch(client_id)
            action: TriggerAction = "noop"
            if self._current is not None and self._recording:
                if expect != "start":
                    live.finish_dictation(self._current)
                    self._recording = False
                    hub.set_state(
                        self._current,
                        "processing",
                        flow=FLOW,
                        flow_kind=_KIND,
                        client_id=client_id,
                        phase="transcribing",
                    )
                    action = "stopped"
            elif expect != "stop":
                # While one is being written: its text is still published.
                action = "started" if self._current is None else "restarted"
                number = live.dictate()
                self._open.add(number)
                self._current, self._recording = number, True
                hub.set_state(number, "recording", flow=FLOW, flow_kind=_KIND, client_id=client_id)
            state = hub.state()
            return {
                "ok": True,
                "flow": FLOW,
                "client_id": client_id,
                "action": action,
                "op_seq": state["op_seq"],
                "state": state["state"],
            }

    def cancel(self, body: CancelRequest) -> CancelResponse:
        self._require_up()
        with self._lock:
            number = self._current
            wanted = body.get("op_seq")
            if number is None or (wanted is not None and wanted != number):
                state: SessionState = "idle" if number is None else "recording" if self._recording else "processing"
                return {"action": "noop", "state": state}
            self._drop_locked(number)
            return {"action": "cancelled", "state": "idle"}

    def shutdown(self, reason: ShutdownReason, timeout: float = 2.0) -> None:
        """Everything open is dropped and a new instance takes over (after a short absence for a
        restart, so that whoever watches sees it go and come back)."""
        self._require_up()
        with self._lock:
            for number in list(self._open):
                self._drop_locked(number)
            old, self._hub = self._hub, EventHub()
            if reason == "restart":
                self._down_until = self._clock() + RESTART_DOWN_S
        old.publish_shutdown(reason)

    def ack(self, body: AckRequest) -> AckResponse:
        self._require_up()
        try:
            return self._hub.ack(
                body["client_id"],
                instance=body["instance"],
                acks=[(ack["result_seq"], ack["status"]) for ack in body["acks"]],
            )
        except UnknownClient:
            raise _gone() from None
        except InstanceMismatch:
            raise DaemonError("http", 409, {"error": "instance mismatch", "instance": self._hub.instance}) from None

    def results(self, state: ResultsQuery, limit: int = 10) -> ResultsResponse:
        self._require_up()
        return self._hub.results(state, limit)

    def close(self) -> None:
        """Stops listening to the live service, drops what is open and ends every waiting poll."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            unsubscribe, self._unsubscribe = self._unsubscribe, None
            for number in list(self._open):
                self._drop_locked(number)
            hub = self._hub
        if unsubscribe is not None:
            unsubscribe()
        hub.publish_shutdown("user_quit")

    # --- internals ---------------------------------------------------------------------------------

    def _drop_locked(self, number: int) -> None:
        """Nothing more is told or published about `number`."""
        self._open.discard(number)
        if self._live is not None:
            self._live.cancel_dictation(number)
        self._hub.cancel(number)
        self._finished_locked(number)

    def _finished_locked(self, number: int) -> None:
        if self._current == number:
            self._current, self._recording = None, False
        self._hub.set_idle(number)  # ignored when a newer operation took over

    def _on_news(self, news: DictationNews) -> None:
        """On the thread of the live service: never blocks for long."""
        with self._lock:
            number = news.dictation
            if number not in self._open:
                return  # cancelled
            match news:
                case DictationOpened():
                    self._hub.set_mic_live(number)
                    return
                case DictationEnded():
                    self._publish_end_locked(news)
                case DictationLost():
                    self._publish_loss_locked(news)
            self._open.discard(number)
            self._finished_locked(number)

    def _publish_end_locked(self, ended: DictationEnded) -> None:
        number = ended.dictation
        if ended.text:
            self._hub.publish_result(ended.text, op_seq=number, kind="transcript", flow=FLOW, final=True)
        elif ended.seconds < TOO_SHORT_S:
            self._hub.publish_warning("no_audio", detail="", message=_("No audio captured."), op_seq=number)
        else:
            self._hub.publish_warning(
                "no_speech",
                detail=f"{ended.seconds:.1f}s of audio",
                message=_("No speech detected."),
                op_seq=number,
            )

    def _publish_loss_locked(self, lost: DictationLost) -> None:
        log.info("dictation %d lost (%s): %s", lost.dictation, lost.why, lost.detail)
        if lost.text:
            self._hub.publish_result(lost.text, op_seq=lost.dictation, kind="transcript", flow=FLOW, final=True)
            message = _("Part of the dictation was lost: {detail}").format(detail=lost.detail)
            self._hub.publish_warning("cut_short", detail=lost.detail, message=message, op_seq=lost.dictation)
        elif lost.why == "microphone":
            message = _("Microphone unavailable: {reason}").format(reason=lost.detail)
            self._hub.publish_error("mic_unavailable", detail=lost.detail, message=message, op_seq=lost.dictation)
        elif lost.why == "engine":
            message = _("Transcription failed: {detail}").format(detail=lost.detail)
            self._hub.publish_error("transcription_failed", detail=lost.detail, message=message, op_seq=lost.dictation)
        # "models": the window of the companion comes up by itself and offers the download.
