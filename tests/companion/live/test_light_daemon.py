"""The daemon API inside the process, over a fake live service."""

from __future__ import annotations

import gettext
import threading
import time
from collections.abc import Callable

import pytest

import app.i18n as i18n_module
from app.companion.client import DaemonError
from app.companion.live.contract import DictationLost, DictationNews
from app.companion.live.light_daemon import RESTART_DOWN_S, LightDaemon
from app.companion.ui.demo_controller import FakeLiveService
from app.protocol.live import DictationEnded, DictationOpened
from app.protocol.models import AckRequest, Event, RegisterResponse, TriggerRequest


@pytest.fixture(autouse=True)
def english(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(i18n_module, "_translation", gettext.NullTranslations())


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


class Bench:
    """A daemon with one registered client, and what that client has not read yet."""

    def __init__(self, live: FakeLiveService | None = None) -> None:
        self.live = live or FakeLiveService()
        self.clock = Clock()
        self.daemon = LightDaemon(self.live, language=lambda: "pt", clock=self.clock)
        self.register()

    def register(self) -> RegisterResponse:
        self.session = self.daemon.register({"client_key": "k" * 16, "capabilities": ["clipboard", "cues"]})
        self.cursor = self.session["cursor"]
        return self.session

    def events(self, wait: int = 0) -> list[Event]:
        response = self.daemon.events(self.session["client_id"], self.session["instance"], self.cursor, wait)
        self.cursor = response["cursor"]
        return response["events"]

    def press(self, expect: str = "toggle") -> tuple[str, int, str]:
        request = TriggerRequest(flow="clipboard", client_id=self.session["client_id"])
        request["expect"] = expect  # type: ignore[typeddict-item]
        response = self.daemon.trigger(request)
        return response["action"], response["op_seq"], response["state"]


def _seen(events: list[Event]) -> list[tuple[object, ...]]:
    seen: list[tuple[object, ...]] = []
    for event in events:
        if event["type"] == "state":
            data = event["data"]
            seen.append(("state", data["op_seq"], data["state"], data["mic_live"]))
        elif event["type"] == "result":
            seen.append(("result", event["data"]["op_seq"], event["data"]["text"]))
        elif event["type"] in ("warning", "error"):
            seen.append((event["type"], event["data"]["op_seq"], event["data"]["code"]))  # type: ignore[typeddict-item]
        else:
            seen.append((event["type"],))
    return seen


def test_a_dictation_goes_from_the_keys_to_the_text() -> None:
    bench = Bench()
    assert bench.press("stop") == ("noop", 0, "idle")
    assert bench.press() == ("started", 1, "recording")
    assert bench.press("start") == ("noop", 1, "recording")
    bench.live.dictation(DictationOpened(1))
    assert bench.press() == ("stopped", 1, "processing")
    assert bench.live.called("finish_dictation") == [(1,)]
    assert bench.press("stop") == ("noop", 1, "processing")
    bench.live.dictation(DictationEnded(1, "ola", 2.0, 100))
    events = bench.events()
    assert _seen(events) == [
        ("state", 1, "recording", False),
        ("state", 1, "recording", True),
        ("state", 1, "processing", False),
        ("result", 1, "ola"),
        ("state", 1, "idle", False),
    ]
    result = events[3]
    assert result["type"] == "result"
    assert result["data"]["needs_delivery"] and result["data"]["final"]
    assert [r["text"] for r in bench.daemon.results("unacked")["results"]] == ["ola"]
    ack = AckRequest(
        client_id=bench.session["client_id"],
        instance=bench.session["instance"],
        acks=[{"result_seq": result["data"]["result_seq"], "status": "delivered", "verified": True}],
    )
    assert bench.daemon.ack(ack)["unacked"] == []


@pytest.mark.parametrize(("seconds", "code"), [(0.1, "no_audio"), (3.0, "no_speech")])
def test_nothing_understood_is_a_warning(seconds: float, code: str) -> None:
    bench = Bench()
    bench.press()
    bench.live.dictation(DictationEnded(1, "", seconds, 0))  # it may end by itself, while still recording
    assert _seen(bench.events())[1:] == [("warning", 1, code), ("state", 1, "idle", False)]
    assert bench.press()[0] == "started"


@pytest.mark.parametrize(
    ("why", "code"), [("microphone", "mic_unavailable"), ("engine", "transcription_failed"), ("models", None)]
)
def test_a_lost_dictation(why: str, code: str | None) -> None:
    bench = Bench()
    bench.press()
    bench.live.dictation(DictationLost(1, why, "boom"))  # type: ignore[arg-type]
    expected: list[tuple[object, ...]] = [("error", 1, code)] if code else []
    assert _seen(bench.events())[1:] == [*expected, ("state", 1, "idle", False)]


def test_a_dictation_that_was_cut_gives_what_it_has(why: str = "engine") -> None:
    bench = Bench()
    bench.press()
    bench.live.dictation(DictationLost(1, why, "boom", "please write"))  # type: ignore[arg-type]
    assert _seen(bench.events())[1:] == [
        ("result", 1, "please write"),
        ("warning", 1, "cut_short"),
        ("state", 1, "idle", False),
    ]


def test_a_restarted_dictation_still_delivers_the_one_before() -> None:
    bench = Bench()
    bench.press()
    bench.press()
    assert bench.press() == ("restarted", 2, "recording")
    bench.live.dictation(DictationEnded(1, "first", 2.0, 0))
    assert bench.daemon.cancel({"op_seq": 1}) == {"action": "noop", "state": "recording"}
    bench.press()
    bench.live.dictation(DictationEnded(2, "second", 2.0, 0))
    events = _seen(bench.events())
    assert [e for e in events if e[0] == "result"] == [("result", 1, "first"), ("result", 2, "second")]
    assert events[-1] == ("state", 2, "idle", False)


def test_cancel_drops_the_current_one() -> None:
    bench = Bench()
    assert bench.daemon.cancel({}) == {"action": "noop", "state": "idle"}
    bench.press()
    assert bench.daemon.cancel({"op_seq": 1}) == {"action": "cancelled", "state": "idle"}
    assert bench.live.called("cancel_dictation") == [(1,)]
    bench.live.dictation(DictationEnded(1, "late", 2.0, 0))
    assert _seen(bench.events()) == [("state", 1, "recording", False), ("state", 1, "idle", False)]


def test_only_the_clipboard_flow_exists() -> None:
    bench = Bench()
    with pytest.raises(DaemonError) as caught:
        bench.daemon.trigger({"flow": "claude_chat"})
    assert (caught.value.kind, caught.value.status) == ("http", 404)
    assert not bench.live.called("dictate")
    health = bench.daemon.health()
    assert health["ready"] and health["audio"] == "ok" and health["lang"] == "pt"
    assert health["flows"] == ["clipboard"] and [f["name"] for f in health["flow_info"]] == ["clipboard"]


def test_hub_refusals_look_like_the_http_ones() -> None:
    bench = Bench()
    for call, status in (
        (lambda: bench.daemon.unregister("nobody"), 410),
        (lambda: bench.daemon.events("nobody", "x", 0, 0), 410),
        (lambda: bench.daemon.ack({"client_id": "nobody", "instance": "x", "acks": []}), 410),
        (lambda: bench.daemon.ack({"client_id": bench.session["client_id"], "instance": "x", "acks": []}), 409),
    ):
        with pytest.raises(DaemonError) as caught:
            call()
        assert (caught.value.kind, caught.value.status) == ("http", status)


def _poll_in_background(bench: Bench) -> tuple[threading.Thread, list[list[Event]]]:
    got: list[list[Event]] = []
    bench.events()
    thread = threading.Thread(target=lambda: got.append(bench.events(wait=25)), daemon=True)
    thread.start()
    time.sleep(0.1)
    assert thread.is_alive()
    return thread, got


@pytest.mark.parametrize(
    ("wake", "expected"),
    [
        (lambda b: b.press(), "state"),
        (lambda b: b.daemon.shutdown("user_quit"), "shutdown"),
        (lambda b: b.daemon.close(), "shutdown"),
    ],
)
def test_the_long_poll_wakes_up(wake: Callable[[Bench], object], expected: str) -> None:
    bench = Bench()
    thread, got = _poll_in_background(bench)
    wake(bench)
    thread.join(3.0)
    assert not thread.is_alive()
    assert got[0][0]["type"] == expected


def test_a_restart_goes_away_and_comes_back_as_another_instance() -> None:
    bench = Bench()
    before = bench.session["instance"]
    bench.press()
    bench.daemon.shutdown("restart")
    assert bench.live.called("cancel_dictation") == [(1,)]
    assert not bench.daemon.probe()
    for call in (bench.daemon.health, bench.press):
        with pytest.raises(DaemonError) as caught:
            call()
        assert caught.value.kind == "offline"
    bench.clock.now += RESTART_DOWN_S
    assert bench.daemon.probe()
    assert bench.register()["instance"] != before
    assert bench.press() == ("started", 2, "recording")


def test_close_stops_listening_and_cancels() -> None:
    bench = Bench()
    bench.press()
    bench.daemon.close()
    bench.daemon.close()
    assert bench.live.called("cancel_dictation") == [(1,)]
    assert not bench.live._dictation_listeners
    assert not bench.daemon.probe()


def test_without_a_live_service_it_is_offline() -> None:
    daemon = LightDaemon(None)
    assert not daemon.probe()
    for call in (daemon.health, lambda: daemon.trigger({}), lambda: daemon.register({})):
        with pytest.raises(DaemonError) as caught:
            call()
        assert caught.value.kind == "offline"
    daemon.close()


class EagerLive(FakeLiveService):
    """Its thread tells about a dictation before `dictate()` has returned."""

    def __init__(self) -> None:
        super().__init__()
        self.threads: list[threading.Thread] = []

    def dictate(self) -> int:
        number = super().dictate()
        news: tuple[DictationNews, ...] = (DictationOpened(number), DictationEnded(number, "quick", 1.0, 0))

        def tell() -> None:
            for item in news:
                self.dictation(item)

        thread = threading.Thread(target=tell, daemon=True)
        thread.start()
        thread.join(0.2)
        self.threads.append(thread)
        return number


def test_news_that_arrive_before_dictate_returns_keep_their_order() -> None:
    live = EagerLive()
    bench = Bench(live)
    bench.press()
    live.threads[0].join(3.0)
    assert _seen(bench.events()) == [
        ("state", 1, "recording", False),
        ("state", 1, "recording", True),
        ("result", 1, "quick"),
        ("state", 1, "idle", False),
    ]
