"""The engine's process: what it is told first, and what happens when it dies."""

from __future__ import annotations

import queue
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest
from live_bench import ScriptedEngine

from app.companion.live.engine_client import RESTARTS_S, EngineClient
from app.protocol.live import Configure, Level, Message, SetActivity, Shutdown, Stage


class ClientBench:
    def __init__(self, folder: Path) -> None:
        self.now = 0.0
        self.volume = 1.0
        self.broken = False
        self.engines: list[ScriptedEngine] = []
        self.events: list[Message] = []
        self.timers: list[tuple[float, Callable[[], None]]] = []
        self._tasks: queue.Queue[Callable[[], None]] = queue.Queue()
        self.client = EngineClient(
            lambda: ["voicemate-engine"],
            lambda: Configure("models", "stt", "voice", volume=self.volume),
            self.events.append,
            self._tasks.put,
            lambda wait, task: self.timers.append((wait, task)),
            lambda: self.now,
            folder / "engine.log",
            spawn=self._spawn,
        )

    def _spawn(self, _command: Sequence[str], _log_file: Path) -> ScriptedEngine:
        if self.broken:
            raise FileNotFoundError("voicemate-engine")
        self.engines.append(ScriptedEngine())
        return self.engines[-1]

    @property
    def engine(self) -> ScriptedEngine:
        return self.engines[-1]

    def runs(self, tasks: int = 1) -> None:
        """What the reader threads left for the conversation's thread."""
        for _ in range(tasks):
            self._tasks.get(timeout=2)()

    def waits(self) -> float:
        """The next timer goes off."""
        wait, task = self.timers.pop(0)
        task()
        return wait


@pytest.fixture
def bench(tmp_path: Path) -> ClientBench:
    bench = ClientBench(tmp_path)
    bench.client.start()
    return bench


def test_it_is_configured_before_anything_else(bench: ClientBench) -> None:
    bench.client.start()  # already running
    bench.client.send(SetActivity("live"))
    bench.volume = 0.5
    bench.client.configure()

    assert len(bench.engines) == 1
    assert bench.engine.told == [
        Configure("models", "stt", "voice"),
        SetActivity("live"),
        Configure("models", "stt", "voice", volume=0.5),
    ]


def test_its_events_arrive_in_order(bench: ClientBench) -> None:
    bench.engine.says(Stage("ready"))
    bench.engine.babbles(b"a library prints something\n")
    bench.engine.babbles(b'{"t": "from another version"}\n')
    bench.engine.says(Level(0.5, 0.1))
    bench.runs(2)

    assert bench.events == [Stage("ready"), Level(0.5, 0.1)]


def test_an_engine_that_dies_is_started_again(bench: ClientBench) -> None:
    bench.engine.dies()
    bench.runs()
    assert bench.events == [Stage("failed", "it ended by itself")]
    assert not bench.client.running

    assert bench.waits() == RESTARTS_S[0]
    assert bench.client.running
    assert bench.engine.told == [Configure("models", "stt", "voice")]


def test_it_gives_up_when_it_always_dies(bench: ClientBench) -> None:
    for wait in RESTARTS_S:
        bench.engine.dies()
        bench.runs()
        assert bench.waits() == wait
    bench.engine.dies()
    bench.runs()
    assert bench.timers == []

    bench.client.start()  # the person tries again
    assert bench.client.running


def test_a_death_after_a_long_time_is_not_one_more(bench: ClientBench) -> None:
    for _ in range(len(RESTARTS_S) + 2):
        bench.now += 3600
        bench.engine.dies()
        bench.runs()
        assert bench.waits() == RESTARTS_S[0]


def test_it_may_not_be_installed(tmp_path: Path) -> None:
    bench = ClientBench(tmp_path)
    bench.broken = True
    bench.client.start()

    assert isinstance(stage := bench.events[0], Stage) and stage.stage == "failed"
    bench.broken = False
    bench.waits()
    assert bench.client.running


def test_stopping_is_not_a_death(bench: ClientBench) -> None:
    engine = bench.engine
    engine.says(Level(0.5, 0.1))
    bench.client.stop()
    bench.client.stop()
    bench.runs(2)

    assert engine.told[-1] == Shutdown()
    assert bench.events == []
    assert bench.timers == []


def test_a_restart_that_is_not_wanted_any_more(bench: ClientBench) -> None:
    bench.engine.dies()
    bench.runs()
    bench.client.stop()
    bench.waits()

    assert not bench.client.running
