"""The one who answers: a persistent Claude Code child without tools, quick enough for a conversation.

It takes one message at a time. Notes wait for their turn; an answer does not wait: it stops
whatever the child is writing. Everything here runs on the conversation's thread; the reader
thread only brings lines to `post`.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal

from app.companion.assistant.login import is_login_failure
from app.companion.assistant.own_session import MODEL_ALIASES, Child, PopenChild, Spawn, find_cli, scrubbed_env
from app.companion.contract import AssistantModel
from app.companion.live import prompts
from app.companion.live.persona import SUMMARIZE

log = logging.getLogger(__name__)

STUCK_S: Final = 1.5  # an interrupted answer that did not stop: the child starts again
SILENT_S: Final = 8.0  # nothing came for a message, not even a failure
_ATTEMPTS: Final = 2  # the CLI goes on trying for minutes; nobody waits that long in a conversation
_TRIES: Final = 3  # children that died in a row before giving up

TalkerTrouble = Literal["no_cli", "signed_out", "limit", "offline", "broken"]


@dataclass(frozen=True)
class TalkerLine:
    """What the child wrote; `None` when it ended. Goes through the queue to `Talker.read`."""

    child: int
    text: str | None


@dataclass(frozen=True)
class Wrote:
    """More of the answer `answer`, or of the notes (0)."""

    answer: int
    text: str


@dataclass(frozen=True)
class Finished:
    """The answer is complete, or was stopped."""

    answer: int
    stopped: bool = False


@dataclass(frozen=True)
class TalkerDown:
    trouble: TalkerTrouble
    detail: str = ""


TalkerEvent = Wrote | Finished | TalkerDown


@dataclass
class _Message:
    answer: int  # 0 = notes
    text: str
    sent: float = 0.0
    wrote: float = 0.0  # when its last words came
    stopping: float = 0.0  # when it was asked to stop


class Talker:
    def __init__(
        self,
        post: Callable[[TalkerLine], None],
        emit: Callable[[TalkerEvent], None],
        folder: Path,
        clock: Callable[[], float],
        brief: Callable[[], str],
        model: Callable[[], AssistantModel],
        *,
        spawn: Spawn = PopenChild,
        environ: Mapping[str, str] | None = None,
        find: Callable[[Mapping[str, str]], str | None] = find_cli,
    ) -> None:
        """`brief` is the system prompt; it is asked again whenever the child has to start again."""
        self._post = post
        self._emit = emit
        self._folder = folder
        self._clock = clock
        self._brief = brief
        self._model = model
        self._spawn = spawn
        self._environ = os.environ if environ is None else environ
        self._find = find
        self._child: Child | None = None
        self._number = 0  # of the child, to ignore the last lines of the one before
        self._current: _Message | None = None
        self._next: _Message | None = None
        self._heard: list[str] = []  # sentences the notes still have to see
        self._deaths = 0

    @property
    def _brief_file(self) -> Path:
        """The command line is not a place for it: other programs can read that one."""
        return self._folder / ".talker.md"

    @property
    def running(self) -> bool:
        return self._child is not None

    def wake(self) -> bool:
        """Ready before it is needed: the first message is the slow one, so it is ours."""
        if self.running:
            return True
        self._deaths = 0
        if not self._launch():
            return False
        self._send(_Message(0, prompts.listening(["..."])))
        return True

    def listen(self, sentence: str) -> None:
        """The person said this and is still talking."""
        self._heard.append(sentence)
        self._go_on()

    def answer(self, answer: int, message: str) -> None:
        """Whatever it is writing stops: this one is what the person is waiting for."""
        self._heard.clear()  # the message has all of it
        self._next = _Message(answer, message)
        if self._child is None:
            self._deaths = 0
            if not self._launch():
                self._next = None
                return
        self._stop_current()
        self._go_on()

    def stop_answering(self) -> bool:
        """True when it had not seen the message yet: it was waiting for the one before to stop."""
        unseen, self._next = self._next is not None, None
        if self._current is not None and self._current.answer:
            self._stop_current()
        return unseen

    def close(self) -> None:
        child, self._child = self._child, None
        self._number += 1
        self._current = self._next = None
        self._heard.clear()
        if child is not None:
            child.close_stdin()
            threading.Thread(target=_end, args=(child,), name="talker-end", daemon=True).start()

    def tick(self) -> None:
        """Now and then: a child that stopped answering is replaced."""
        current, now = self._current, self._clock()
        if current is None:
            return
        stuck = current.stopping and now - current.stopping > STUCK_S
        silent = now - (current.wrote or current.sent) > SILENT_S
        if stuck or silent:
            log.warning("the talker is %s, starting it again", "stuck" if stuck else "silent")
            self._restart("offline" if silent else "broken")

    # --- the child -----------------------------------------------------------------------------

    def read(self, line: TalkerLine) -> None:
        if line.child != self._number:
            return
        if line.text is None:
            log.warning("the talker ended by itself")
            self._child = None
            self._restart("broken")
            return
        try:
            event = json.loads(line.text)
        except ValueError:
            log.info("talker: %s", line.text.strip()[:300])
            return
        if isinstance(event, dict):
            self._event(event)

    def _event(self, event: dict[str, Any]) -> None:
        current = self._current
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":  # it has read it
            self._brief_file.unlink(missing_ok=True)
        elif kind == "stream_event" and current is not None:
            delta = event.get("event", {}).get("delta", {})
            text = delta.get("text", "") if delta.get("type") == "text_delta" else ""
            if text and not current.stopping:
                current.wrote = self._clock()
                self._deaths = 0
                self._emit(Wrote(current.answer, text))
        elif kind == "result" and current is not None:
            self._current = None
            failure = "" if current.stopping or not event.get("is_error") else str(event.get("result", ""))
            if failure or (event.get("is_error") and not current.stopping):
                self._emit(TalkerDown(_trouble(failure), failure[:300]))
            self._emit(Finished(current.answer, stopped=bool(current.stopping)))
            self._go_on()
        elif kind == "system" and event.get("subtype") == "api_retry" and current is not None:
            if current.answer and not current.stopping and event.get("attempt", 0) >= _ATTEMPTS:
                status = event.get("error_status")
                self._emit(TalkerDown(_refusal(status), f"status {status}"))
                self._stop_current()

    def _go_on(self) -> None:
        if self._current is not None or self._child is None:
            return
        if self._next is not None:
            message, self._next = self._next, None
            self._send(message)
        elif self._heard:
            message = _Message(0, prompts.listening(self._heard))
            self._heard = []
            self._send(message)

    def _send(self, message: _Message) -> None:
        message.sent = self._clock()
        self._current = message
        self._write({"type": "user", "message": {"role": "user", "content": message.text}})

    def _stop_current(self) -> None:
        if self._current is not None and not self._current.stopping:
            self._current.stopping = self._clock()
            request = {"subtype": "interrupt"}
            self._write({"type": "control_request", "request_id": f"stop-{self._number}", "request": request})

    def _write(self, message: dict[str, object]) -> None:
        if self._child is None:
            return
        try:
            self._child.write_line(json.dumps(message, ensure_ascii=False))
        except (OSError, ValueError) as error:  # its last line comes through `read`
            log.warning("the talker does not listen: %s", error)

    def _launch(self) -> bool:
        cli = self._find(self._environ)
        if cli is None:
            self._emit(TalkerDown("no_cli"))
            return False
        environ = scrubbed_env(self._environ)
        environ["MAX_THINKING_TOKENS"] = "0"  # it has to answer in half a second
        self._number += 1
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            self._brief_file.write_text(self._brief(), encoding="utf-8")
            command = talker_command(cli, MODEL_ALIASES[self._model()], self._brief_file)
            child = self._spawn(command, self._folder, environ)
        except OSError as error:
            self._emit(TalkerDown("no_cli", str(error)))
            return False
        self._child = child
        threading.Thread(target=self._read_all, args=(child, self._number), name="talker", daemon=True).start()
        return True

    def _read_all(self, child: Child, number: int) -> None:
        while (line := child.read_line()) is not None:
            self._post(TalkerLine(number, line))
        self._post(TalkerLine(number, None))

    def _restart(self, trouble: TalkerTrouble) -> None:
        """The answer in progress is asked again, once; then the person is told."""
        waiting = self._next or (self._current if self._current and self._current.answer else None)
        wrote = self._current is not None and self._current is waiting and self._current.wrote
        stopped = self._current is not None and self._current is waiting and self._current.stopping
        self.close()
        self._deaths += 1
        if self._deaths >= _TRIES:
            self._emit(TalkerDown(trouble))
            return
        if not self._launch() or waiting is None:
            return
        if wrote or stopped:
            self._emit(Finished(waiting.answer, stopped=True))
        else:
            self._next = _Message(waiting.answer, waiting.text)
            self._go_on()


def summarizer(
    folder: Path, *, spawn: Spawn = PopenChild, find: Callable[[Mapping[str, str]], str | None] = find_cli
) -> Callable[[str], str]:
    """One question to the small model, with no tools: it shortens a long personality. Blocks."""

    def ask(text: str) -> str:
        cli = find(os.environ)
        if cli is None:
            return ""
        try:
            folder.mkdir(parents=True, exist_ok=True)
            brief = folder / ".summary.md"
            brief.write_text(SUMMARIZE, encoding="utf-8")
            child = spawn(
                [
                    cli,
                    "-p",
                    "--model",
                    MODEL_ALIASES["haiku"],
                    "--tools",
                    "",
                    "--system-prompt-file",
                    str(brief),
                    "--setting-sources",
                    "",
                    "--strict-mcp-config",
                    "--no-session-persistence",
                    "--disable-slash-commands",
                ],
                folder,
                scrubbed_env(os.environ),
            )
            child.write_line(text)
            child.close_stdin()
            lines = []
            while (line := child.read_line()) is not None:
                lines.append(line)
        except OSError as error:
            log.warning("cannot summarise the personality: %s", error)
            return ""
        return "\n".join(line.rstrip("\n") for line in lines) if child.wait(timeout=10) == 0 else ""

    return ask


def talker_command(cli: str, model: str, brief: Path) -> list[str]:
    """No tools, no settings, no session on disk: only the model and its instructions."""
    return [
        cli,
        "-p",
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--verbose",
        "--include-partial-messages",
        "--model",
        model,
        "--effort",
        "low",
        "--tools",
        "",
        "--system-prompt-file",
        str(brief),
        "--setting-sources",
        "",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--disable-slash-commands",
    ]


def _trouble(text: str) -> TalkerTrouble:
    lowered = text.lower()
    if is_login_failure(text):
        return "signed_out"
    if "limit" in lowered or "quota" in lowered:
        return "limit"
    if any(word in lowered for word in ("connect", "network", "internet", "timed out", "timeout", "enotfound")):
        return "offline"
    return "broken"


def _refusal(status: object) -> TalkerTrouble:
    if status is None:  # nobody answered at all
        return "offline"
    return "signed_out" if status in (401, 403) else "broken"


def _end(child: Child) -> None:
    if child.wait(3.0) is None:
        child.kill()
