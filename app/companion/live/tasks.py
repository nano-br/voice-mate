"""What the talker asks for and somebody has to go and do, while the conversation goes on.

Each task is a Claude Code process of its own, with tools, that ends when it has something to tell.
What it may not do by itself it asks (`TaskAsks`) and waits for `decide`. The reader threads only
bring lines to `post`; everything else runs on the conversation's thread.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path, PurePath
from typing import Any, Final
from urllib.parse import urlsplit

from app.companion.assistant.mcp_server import McpServer, answer_request, refuse_request
from app.companion.assistant.own_session import MODEL_ALIASES, Child, PopenChild, Spawn, find_cli, scrubbed_env
from app.companion.contract import AssistantEffort, AssistantModel, AssistantPermission
from app.companion.live.contract import TaskStep

log = logging.getLogger(__name__)

AT_ONCE: Final = 2  # each one is a process of about 250 MB; the others wait
_END_S: Final = 3.0  # for a process to end by itself
_LONG: Final = 90  # letters of what a task is doing
_LONGEST: Final = 20_000  # letters of one thing it asks for: nobody reads more, and the window has to show it

_STEPS: Final[Mapping[str, TaskStep]] = {
    "Read": "reading",
    "Glob": "reading",
    "Grep": "reading",
    "LS": "reading",
    "WebSearch": "searching",
    "WebFetch": "browsing",
    "Bash": "running",
    "PowerShell": "running",
    "Edit": "writing",
    "Write": "writing",
    "NotebookEdit": "writing",
}
# The part of a tool's input that says the most to the person, in this order.
_TELLING: Final = ("description", "query", "url", "file_path", "path", "pattern", "command", "title", "message")


@dataclass(frozen=True)
class TaskStepped:
    task: int
    step: TaskStep
    detail: str = ""  # what it reads, looks for or runs


@dataclass(frozen=True)
class TaskAsks:
    """It wants to do something that needs the person's word."""

    task: int
    what: str  # in the words of the task
    exactly: str  # the command, the file, the address


@dataclass(frozen=True)
class TaskEnded:
    task: int
    worked: bool
    text: str


TaskNews = TaskStepped | TaskAsks | TaskEnded


@dataclass(frozen=True)
class TaskLine:
    """What the process of a task wrote; `None` when it ended. Goes through the queue to `read`."""

    task: int
    text: str | None


@dataclass(frozen=True)
class Worker:
    """How a task is done, decided when it begins."""

    brief: str  # added to Claude Code's own instructions
    model: AssistantModel = "sonnet"
    effort: AssistantEffort = "low"
    permission: AssistantPermission = "acceptEdits"
    servers: Mapping[str, McpServer] = field(default_factory=dict)
    folders: tuple[str, ...] = ()  # it may read them besides its own
    tools: tuple[str, ...] = ()  # of Claude Code, allowed without asking besides the usual ones


@dataclass(frozen=True)
class _Asking:
    request: str  # its id
    tool_input: dict[str, Any]
    news: TaskAsks


@dataclass
class _Work:
    request: str
    child: Child | None = None
    servers: Mapping[str, McpServer] = field(default_factory=dict)
    asking: deque[_Asking] = field(default_factory=deque)  # the person is asked one thing at a time


class TaskRunner:
    def __init__(
        self,
        post: Callable[[TaskLine], None],
        emit: Callable[[TaskNews], None],
        folder: Path,
        worker: Callable[[], Worker],
        *,
        spawn: Spawn = PopenChild,
        environ: Mapping[str, str] | None = None,
        find: Callable[[Mapping[str, str]], str | None] = find_cli,
    ) -> None:
        self._post = post
        self._emit = emit
        self._folder = folder
        self._worker = worker
        self._spawn = spawn
        self._environ = os.environ if environ is None else environ
        self._find = find
        self._works: dict[int, _Work] = {}  # those with a process
        self._waiting: deque[tuple[int, str]] = deque()

    @property
    def running(self) -> bool:
        return bool(self._works or self._waiting)

    def start(self, task: int, request: str) -> None:
        self._waiting.append((task, request))
        self._emit(TaskStepped(task, "waiting"))
        self._next()

    def decide(self, task: int, allowed: bool) -> None:
        """The person's word about what this task asked last."""
        work = self._works.get(task)
        if work is None or not work.asking:
            return
        asking = work.asking.popleft()
        answer: dict[str, object] = {"behavior": "allow", "updatedInput": asking.tool_input}
        if not allowed:
            answer = {"behavior": "deny", "message": "They said no. Do not try it in another way."}
        response = {"subtype": "success", "request_id": asking.request, "response": answer}
        _write(work.child, {"type": "control_response", "response": response})
        if work.asking:
            self._emit(work.asking[0].news)

    def cancel(self, task: int) -> None:
        self._waiting = deque(item for item in self._waiting if item[0] != task)
        self._end(task, now=True)
        self._next()

    def close(self) -> None:
        self._waiting.clear()
        for task in list(self._works):
            self._end(task, now=True)

    # --- the processes -------------------------------------------------------------------------

    def read(self, line: TaskLine) -> None:
        work = self._works.get(line.task)
        if work is None:
            return
        if line.text is None:
            self._finish(line.task, False, "It stopped before the end.")
            return
        try:
            event = json.loads(line.text)
        except ValueError:
            log.info("task %d: %s", line.task, line.text.strip()[:300])
            return
        if isinstance(event, dict):
            self._event(line.task, work, event)

    def _event(self, task: int, work: _Work, event: dict[str, Any]) -> None:
        match event.get("type"):
            case "assistant" if not work.asking:  # another step at the same time does not answer the question
                content = event.get("message", {}).get("content", [])
                for block in content if isinstance(content, list) else []:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        name = str(block.get("name", ""))
                        self._emit(TaskStepped(task, _STEPS.get(name, "thinking"), _telling(block.get("input"))))
            case "control_request":
                self._requested(task, work, event)
            case "control_cancel_request":
                self._not_asked_any_more(task, work, event.get("request_id"))
            case "result":
                self._finish(task, not event.get("is_error"), str(event.get("result") or "").strip())

    def _requested(self, task: int, work: _Work, event: dict[str, Any]) -> None:
        identity, request = event.get("request_id"), event.get("request")
        if not isinstance(identity, str) or not isinstance(request, dict):
            return
        match request.get("subtype"):
            case "mcp_message":  # a tool may take a few seconds
                servers, child = work.servers, work.child
                threading.Thread(
                    target=lambda: _write(child, answer_request(servers, identity, request)),
                    name=f"task-{task}-tool",
                    daemon=True,
                ).start()
            case "can_use_tool":
                tool_input = request.get("input")
                tool_input = tool_input if isinstance(tool_input, dict) else {}
                name = str(request.get("display_name") or request.get("tool_name") or "")
                what = str(request.get("description") or "").strip() or f"{name} {_telling(tool_input)}".strip()
                work.asking.append(_Asking(identity, tool_input, TaskAsks(task, what, _exactly(tool_input) or name)))
                if len(work.asking) == 1:
                    self._emit(work.asking[0].news)
            case other:
                _write(work.child, refuse_request(identity, f"unsupported control request: {other}"))

    def _not_asked_any_more(self, task: int, work: _Work, request: object) -> None:
        first = work.asking[0] if work.asking else None
        work.asking = deque(asking for asking in work.asking if asking.request != request)
        if first is not None and first.request == request:
            self._emit(work.asking[0].news if work.asking else TaskStepped(task, "thinking"))

    def _next(self) -> None:
        while self._waiting and len(self._works) < AT_ONCE:
            task, request = self._waiting.popleft()
            self._launch(task, request)

    def _launch(self, task: int, request: str) -> None:
        worker = self._worker()
        cli = self._find(self._environ)
        if cli is None:
            self._emit(TaskEnded(task, False, "Claude Code is not installed."))
            return
        self._folder.mkdir(parents=True, exist_ok=True)
        brief = self._folder / f".task-{task}.md"  # not in the command line, which other programs can read
        try:
            brief.write_text(worker.brief, encoding="utf-8")
            child = self._spawn(worker_command(cli, worker, brief), self._folder, scrubbed_env(self._environ))
        except OSError as error:
            log.warning("cannot start a task: %s", error)
            self._emit(TaskEnded(task, False, str(error)))
            return
        self._works[task] = _Work(request, child, worker.servers)
        threading.Thread(target=self._read_all, args=(task, child, brief), name=f"task-{task}", daemon=True).start()
        initialize: dict[str, object] = {"subtype": "initialize", "hooks": None, "sdkMcpServers": list(worker.servers)}
        _write(child, {"type": "control_request", "request_id": "start", "request": initialize})
        _write(child, {"type": "user", "message": {"role": "user", "content": request}})
        self._emit(TaskStepped(task, "thinking"))

    def _read_all(self, task: int, child: Child, brief: Path) -> None:
        while (line := child.read_line()) is not None:
            if brief.exists() and '"init"' in line:
                brief.unlink(missing_ok=True)
            self._post(TaskLine(task, line))
        brief.unlink(missing_ok=True)
        self._post(TaskLine(task, None))

    def _finish(self, task: int, worked: bool, text: str) -> None:
        self._end(task, now=False)
        self._emit(TaskEnded(task, worked, text))
        self._next()

    def _end(self, task: int, now: bool) -> None:
        work = self._works.pop(task, None)
        if work is None or work.child is None:
            return
        child = work.child
        if now:  # so that what it is running ends too
            _write(child, {"type": "control_request", "request_id": "stop", "request": {"subtype": "interrupt"}})
        threading.Thread(target=_close, args=(child,), name=f"task-{task}-end", daemon=True).start()


def worker_command(cli: str, worker: Worker, brief: Path) -> list[str]:
    """Claude Code with its tools. What needs permission is asked through the standard streams."""
    allowed = ["WebSearch", "WebFetch", *worker.tools, *(f"mcp__{server}" for server in worker.servers)]
    return [
        cli,
        "-p",
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--verbose",
        "--model",
        MODEL_ALIASES[worker.model],
        "--effort",
        worker.effort,
        "--permission-mode",
        worker.permission,
        "--permission-prompt-tool",
        "stdio",
        "--allowedTools",
        ",".join(allowed),
        "--disallowedTools",
        "AskUserQuestion",
        "--append-system-prompt-file",
        str(brief),
        "--no-session-persistence",
        *[word for folder in worker.folders for word in ("--add-dir", folder)],
    ]


def _telling(tool_input: object) -> str:
    """A few words about what a tool was asked to do."""
    if not isinstance(tool_input, dict):
        return ""
    for name in _TELLING:
        value = tool_input.get(name)
        if not isinstance(value, str) or not value.strip():
            continue
        text = " ".join(value.split())
        if name == "url":
            text = urlsplit(text).hostname or text
        elif name in ("file_path", "path"):
            text = PurePath(text.replace("\\", "/")).name
        return _clipped(text, _LONG)
    return ""


def _exactly(tool_input: Mapping[str, object]) -> str:
    """All of what it would do: nobody can allow what they did not see."""
    lines: list[str] = []
    for name, value in tool_input.items():
        text = (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)).strip()
        if len(text) > _LONGEST:
            text = f"{text[:_LONGEST]}\n[... +{len(text) - _LONGEST}]"
        if not text or (name == "description" and "command" in tool_input):  # that one is the question itself
            continue
        if name == "command":
            lines.insert(0, text)
        else:
            lines.append(f"{name}: {text}")
    return "\n".join(lines)


def _clipped(text: str, long: int) -> str:
    return text if len(text) <= long else f"{text[: long - 3].rstrip()}..."


def _write(child: Child | None, message: Mapping[str, object]) -> None:
    if child is None:
        return
    try:
        child.write_line(json.dumps(message, ensure_ascii=False))
    except (OSError, ValueError) as error:  # its last line comes through `read`
        log.info("a task does not listen: %s", error)


def _close(child: Child) -> None:
    child.close_stdin()
    if child.wait(_END_S) is None:
        child.kill()
