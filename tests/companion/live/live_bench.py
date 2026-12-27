"""A conversation with everything around it played by the test: the engine, the talker, the tasks."""

from __future__ import annotations

import json
import queue
import threading
from pathlib import Path
from typing import Any, TypeVar

from app.companion.live.contract import LiveTrouble, LiveView
from app.companion.live.conversation import Conversation
from app.companion.live.talker import Finished, Wrote
from app.protocol.live import (
    Hush,
    Interrupted,
    Message,
    Partial,
    Paused,
    Say,
    SpeechEnded,
    SpeechStarted,
    SpeechTrack,
    Stage,
    TurnEnded,
    Woke,
    decode,
    encode,
)

_M = TypeVar("_M", bound=Message)


class ToldEngine:
    def __init__(self) -> None:
        self.sent: list[Message] = []

    def send(self, message: Message) -> None:
        self.sent.append(message)


class ToldTalker:
    def __init__(self) -> None:
        self.asked: list[tuple[int, str]] = []
        self.heard: list[str] = []
        self.stops = self.wakes = 0
        self.busy = False  # still stopping another message: it has not seen the last one

    def wake(self) -> bool:
        self.wakes += 1
        return True

    def listen(self, sentence: str) -> None:
        self.heard.append(sentence)

    def answer(self, answer: int, message: str) -> None:
        self.asked.append((answer, message))

    def stop_answering(self) -> bool:
        self.stops += 1
        return self.busy


class ToldTasks:
    def __init__(self) -> None:
        self.started: list[tuple[int, str]] = []
        self.decided: list[tuple[int, bool]] = []
        self.cancelled: list[int] = []

    def start(self, task: int, request: str) -> None:
        self.started.append((task, request))

    def decide(self, task: int, allowed: bool) -> None:
        self.decided.append((task, allowed))

    def cancel(self, task: int) -> None:
        self.cancelled.append(task)


class Phrases:
    def greeting(self) -> str:
        return "Oi!"

    def filler(self) -> str:
        return "Hum, deixa eu ver."

    def openers(self) -> tuple[str, ...]:
        return "Claro!", "Olha,"

    def trouble(self, trouble: LiveTrouble) -> str:
        return f"Problema: {trouble}."


class LiveBench:
    def __init__(self) -> None:
        self.now = 1000.0
        self.engine, self.talker, self.tasks = ToldEngine(), ToldTalker(), ToldTasks()
        self.views: list[LiveView] = []
        self.rules: list[tuple[str, bool]] = []
        self.changes: list[tuple[str, str]] = []  # the settings it asked to change
        self.refusal = ""  # why the change is refused
        self.live = Conversation(
            self.engine,
            self.talker,
            self.tasks,
            Phrases(),
            lambda: self.now,
            changed=self.views.append,
            adjust=self._adjust,
            keep=self._keep,
        )
        self._turn = 0
        self.live.engine_event(Stage("ready"))
        self.engine.sent.clear()

    def _keep(self, text: str, forget: bool) -> str:
        self.rules.append((text, forget))
        return ""

    def _adjust(self, key: str, value: str) -> str:
        self.changes.append((key, value))
        return self.refusal

    # --- what happened -------------------------------------------------------------------------

    @property
    def view(self) -> LiveView:
        return self.live.view

    @property
    def question(self) -> str:
        """The last message that asked the talker for an answer."""
        return self.talker.asked[-1][1]

    def told(self, kind: type[_M]) -> list[_M]:
        return [message for message in self.engine.sent if isinstance(message, kind)]

    @property
    def reply(self) -> int:
        """The one the engine was told about last."""
        return self.told(Say)[-1].reply

    def spoken(self, reply: int = 0) -> list[str]:
        """What the engine was asked to say in a reply, the last one by default."""
        return [say.text for say in self.told(Say) if say.reply == (reply or self.reply) and say.text]

    # --- the person ----------------------------------------------------------------------------

    def begins(self) -> int:
        self._turn += 1
        self.live.engine_event(SpeechStarted(self._turn, self.now))
        return self._turn

    def saying(self, text: str) -> None:
        self.live.engine_event(Partial(self._turn, text, 0))

    def pauses(self, text: str, finished: float = 0.9, wait: float = 0.7) -> None:
        self.live.engine_event(Paused(self._turn, text, finished, self.now, wait))

    def ends(self, text: str) -> None:
        self.live.engine_event(TurnEnded(self._turn, text, self.now - 1, self.now))

    def says(self, text: str, finished: float = 0.9) -> None:
        """A whole turn."""
        self.begins()
        self.pauses(text, finished)
        self.ends(text)

    def interrupts(self, heard: str) -> None:
        reply = self.reply
        self.live.engine_event(Interrupted(reply, heard, self.now))
        self.live.engine_event(SpeechEnded(reply, "interrupted", self.now))
        self.begins()

    def wakes(self) -> None:
        self.live.engine_event(Woke("p1", 0.9, self.now))

    # --- the assistant -------------------------------------------------------------------------

    def writes(self, text: str, *, done: bool = True) -> None:
        """The talker answers its last question."""
        answer = self.talker.asked[-1][0]
        self.live.talker_event(Wrote(answer, text))
        if done:
            self.live.talker_event(Finished(answer))

    def takes_notes(self, text: str, *, stopped: bool = False) -> None:
        self.live.talker_event(Wrote(0, text))
        self.live.talker_event(Finished(0, stopped))

    def plays(self, piece: int = 0) -> None:
        """A piece of the last reply reaches the loudspeaker."""
        say = next(say for say in self.told(Say) if say.reply == self.reply and say.piece == piece)
        self.live.engine_event(SpeechTrack(say.reply, piece, say.text, self.now, 1.0))

    def finishes(self) -> None:
        self.live.engine_event(SpeechEnded(self.reply, "finished", self.now))

    def answers(self, text: str) -> None:
        """Writes it and says all of it."""
        self.writes(text)
        for piece in range(len(self.spoken())):
            self.plays(piece)
        self.finishes()

    # --- time ----------------------------------------------------------------------------------

    def passes(self, seconds: float) -> None:
        self.now += seconds
        self.live.tick()

    @property
    def hushed(self) -> list[int]:
        return [hush.reply for hush in self.told(Hush)]


class ScriptedChild:
    """A Claude Code process: writes the lines a test puts in it and keeps what it was told."""

    def __init__(self, command: list[str], cwd: Path, env: dict[str, str]) -> None:
        self.command, self.cwd, self.env = command, cwd, env
        self.brief_file = next(Path(after) for name, after in zip(command, command[1:]) if name.endswith("prompt-file"))
        self.brief = self.brief_file.read_text(encoding="utf-8")
        self.written: list[dict[str, Any]] = []
        self.deaf = False
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._told = threading.Condition()

    def write_line(self, line: str) -> None:
        if self.deaf:
            raise BrokenPipeError
        with self._told:
            self.written.append(json.loads(line))
            self._told.notify_all()

    def waits_for(self, kind: str) -> dict[str, Any]:
        """The last line of this kind, which another thread may still be writing."""

        def found() -> list[dict[str, Any]]:
            return [line for line in self.written if line["type"] == kind]

        with self._told:
            assert self._told.wait_for(found, timeout=2), kind
        return found()[-1]

    def read_line(self) -> str | None:
        return self._lines.get()

    def close_stdin(self) -> None:
        self._lines.put(None)

    def wait(self, timeout: float) -> int | None:
        return 0

    def kill(self) -> None: ...

    def put(self, line: str | None) -> None:
        self._lines.put(line)

    @property
    def asked(self) -> list[str]:
        return [line["message"]["content"] for line in self.written if line["type"] == "user"]

    @property
    def interrupts(self) -> int:
        return sum(line["type"] == "control_request" for line in self.written)


class ScriptedEngine:
    """The process of the light engine, the same way."""

    def __init__(self) -> None:
        self.told: list[Message | None] = []
        self.ended = False
        self._lines: queue.Queue[bytes] = queue.Queue()
        self._said = self._read = 0
        self._reads = threading.Condition()

    def write(self, line: bytes) -> None:
        if self.ended:
            raise BrokenPipeError
        self.told.append(decode(line))

    def read_line(self) -> bytes:
        with self._reads:
            self._read += 1  # so it is done with the lines before this one
            self._reads.notify_all()
        return self._lines.get()

    def end(self, timeout: float) -> None:
        self.ended = True
        self._lines.put(b"")

    def says(self, message: Message) -> None:
        self.babbles(encode(message).encode() + b"\n")

    def babbles(self, line: bytes) -> None:
        self._said += 1
        self._lines.put(line)

    def was_heard(self) -> bool:
        """Waits until all it said was read, in the thread of whoever reads."""
        with self._reads:
            return self._reads.wait_for(lambda: self._read > self._said, timeout=5)

    def dies(self) -> None:
        self._lines.put(b"")
