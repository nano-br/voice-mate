"""The processes that do the tasks: how many at once, what they are doing, what they may not do alone."""

from __future__ import annotations

import json
import queue
from pathlib import Path
from typing import Any

import pytest
from live_bench import ScriptedChild

from app.companion.assistant.mcp_server import McpServer, Tool
from app.companion.live.tasks import (
    AT_ONCE,
    TaskAsks,
    TaskEnded,
    TaskLine,
    TaskNews,
    TaskRunner,
    TaskStepped,
    Worker,
)


class RunnerBench:
    def __init__(self, folder: Path, *, cli: str | None = "claude") -> None:
        self.children: list[ScriptedChild] = []
        self.events: list[TaskNews] = []
        self.lines: queue.Queue[TaskLine] = queue.Queue()
        self.worker = Worker("the hands")

        def spawn(command: list[str], cwd: Path, env: dict[str, str]) -> ScriptedChild:
            self.children.append(ScriptedChild(command, cwd, env))
            return self.children[-1]

        self.runner = TaskRunner(
            self.lines.put,
            self.events.append,
            folder,
            lambda: self.worker,
            spawn=spawn,
            environ={"PATH": "x"},
            find=lambda _environ: cli,
        )

    def starts(self, task: int, request: str) -> ScriptedChild:
        self.runner.start(task, request)
        self.events.clear()
        return self.children[-1]

    def comes(self, child: ScriptedChild, *lines: dict[str, Any] | str | None) -> list[TaskNews]:
        before = len(self.events)
        for line in lines:
            child.put(json.dumps(line) if isinstance(line, dict) else line)
            self.runner.read(self.lines.get(timeout=2))
        return self.events[before:]


@pytest.fixture
def bench(tmp_path: Path) -> RunnerBench:
    return RunnerBench(tmp_path / "live")


def uses(tool: str, **tool_input: object) -> dict[str, Any]:
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": tool, "input": tool_input}]}}


def asks(request: str, tool: str, says: str = "", /, **tool_input: object) -> dict[str, Any]:
    body = {"subtype": "can_use_tool", "tool_name": tool, "display_name": tool, "input": tool_input}
    return {"type": "control_request", "request_id": request, "request": {**body, "description": says}}


def answers(child: ScriptedChild) -> list[dict[str, Any]]:
    return [line["response"] for line in child.written if line["type"] == "control_response"]


def test_a_task_from_beginning_to_end(bench: RunnerBench) -> None:
    bench.runner.start(1, "Pesquisar o preço da passagem")
    assert bench.events == [TaskStepped(1, "waiting"), TaskStepped(1, "thinking")]
    child = bench.children[0]
    assert child.asked == ["Pesquisar o preço da passagem"]
    assert child.brief == "the hands"

    news = bench.comes(
        child,
        {"type": "system", "subtype": "init"},
        uses("WebSearch", query="passagem Florianópolis janeiro"),
        uses("WebFetch", url="https://www.example.com/voos?x=1", prompt="price"),
        uses("Read", file_path="C:\\Users\\you\\notas\\viagem.md"),
        uses("PowerShell", command="Get-Date", description="Ver a data de hoje"),
        uses("TodoWrite"),
        {"type": "result", "is_error": False, "result": " Duzentos reais. "},
    )
    assert news == [
        TaskStepped(1, "searching", "passagem Florianópolis janeiro"),
        TaskStepped(1, "browsing", "www.example.com"),
        TaskStepped(1, "reading", "viagem.md"),
        TaskStepped(1, "running", "Ver a data de hoje"),
        TaskStepped(1, "thinking"),
        TaskEnded(1, True, "Duzentos reais."),
    ]
    assert not child.brief_file.exists()
    assert bench.comes(child) == []


def test_its_command_line(bench: RunnerBench) -> None:
    bench.worker = Worker("the hands", "opus", "high", "default", {"voicemate": McpServer("voicemate", [])})
    command = bench.starts(1, "x").command

    def after(name: str) -> str:
        return command[command.index(name) + 1]

    assert (after("--model"), after("--effort"), after("--permission-mode")) == ("opus", "high", "default")
    assert after("--allowedTools") == "WebSearch,WebFetch,mcp__voicemate"
    assert after("--permission-prompt-tool") == "stdio"
    assert "the hands" not in command


def test_the_tools_of_voicemate_answer(bench: RunnerBench) -> None:
    tool = Tool("ping", "", {"type": "object"}, lambda _arguments: "pong")
    bench.worker = Worker("the hands", servers={"voicemate": McpServer("voicemate", [tool])})
    child = bench.starts(1, "x")
    call = {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "ping", "arguments": {}}}
    request = {"subtype": "mcp_message", "server_name": "voicemate", "message": call}
    bench.comes(child, {"type": "control_request", "request_id": "r1", "request": request})

    reply = child.waits_for("control_response")["response"]
    assert reply["request_id"] == "r1"
    assert reply["response"]["mcp_response"]["result"]["content"] == [{"type": "text", "text": "pong"}]


def test_only_a_few_at_once(bench: RunnerBench) -> None:
    for task in range(1, AT_ONCE + 2):
        bench.runner.start(task, f"task {task}")
    assert len(bench.children) == AT_ONCE
    assert bench.events[-1] == TaskStepped(AT_ONCE + 1, "waiting")

    bench.comes(bench.children[0], {"type": "result", "result": "ok"})
    assert bench.children[-1].asked == [f"task {AT_ONCE + 1}"]


def test_what_it_may_not_do_by_itself(bench: RunnerBench) -> None:
    child = bench.starts(1, "x")
    first = asks("r1", "PowerShell", "Abrir a planilha", command="start gastos.xlsx", description="Abrir a planilha")
    second = asks("r2", "Write", file_path="C:/notas/a.txt", content="x" * 900)
    assert bench.comes(child, first, second) == [TaskAsks(1, "Abrir a planilha", "start gastos.xlsx")]
    assert answers(child) == []

    bench.events.clear()
    bench.runner.decide(1, True)
    allowed = {"behavior": "allow", "updatedInput": first["request"]["input"]}
    assert answers(child) == [{"subtype": "success", "request_id": "r1", "response": allowed}]
    (ask,) = bench.events  # only now they are asked about the second
    assert isinstance(ask, TaskAsks)
    assert ask.what == "Write a.txt"
    assert ask.exactly == f"file_path: C:/notas/a.txt\ncontent: {'x' * 900}"

    bench.runner.decide(1, False)
    bench.runner.decide(1, True)
    assert [answer["response"]["behavior"] for answer in answers(child)] == ["allow", "deny"]


def test_all_of_what_it_wants_is_shown(bench: RunnerBench) -> None:
    child = bench.starts(1, "x")
    wants = asks("r1", "Bash", "Limpar", description="Limpar", timeout=5000, command=" rm a ", run_in_background=True)
    (command,) = bench.comes(child, wants)
    bench.runner.decide(1, True)
    (long,) = bench.comes(child, asks("r2", "Write", content="x" * 30_000, file_path=""))

    assert isinstance(command, TaskAsks) and isinstance(long, TaskAsks)
    assert command.exactly == "rm a\ntimeout: 5000\nrun_in_background: true"
    assert long.exactly == f"content: {'x' * 20_000}\n[... +10000]"  # and it says that there is more


def test_another_step_does_not_take_the_question_back(bench: RunnerBench) -> None:
    child = bench.starts(1, "x")
    bench.comes(child, asks("r1", "PowerShell", "Abrir a planilha", command="start gastos.xlsx"))

    assert bench.comes(child, uses("Read", file_path="notas.md")) == []
    bench.runner.decide(1, True)
    assert bench.comes(child, uses("Read", file_path="notas.md")) == [TaskStepped(1, "reading", "notas.md")]


def test_a_question_taken_back(bench: RunnerBench) -> None:
    child = bench.starts(1, "x")
    bench.comes(child, asks("r1", "Bash", "one", command="a"), asks("r2", "Bash", "two", command="b"))

    def forget(request: str) -> dict[str, Any]:
        return {"type": "control_cancel_request", "request_id": request}

    assert bench.comes(child, forget("r1")) == [TaskAsks(1, "two", "b")]
    assert bench.comes(child, forget("r1"), forget("r2")) == [TaskStepped(1, "thinking")]
    bench.runner.decide(1, True)
    assert answers(child) == []


def test_other_requests_are_refused(bench: RunnerBench) -> None:
    child = bench.starts(1, "x")
    bench.comes(child, {"type": "control_request", "request_id": "r1", "request": {"subtype": "hook_callback"}})

    assert answers(child)[0]["subtype"] == "error"


def test_a_process_that_dies_is_a_task_that_failed(bench: RunnerBench) -> None:
    child = bench.starts(1, "x")

    assert bench.comes(child, "a line that is not JSON", None) == [TaskEnded(1, False, "It stopped before the end.")]


def test_cancelling_stops_what_it_was_doing(bench: RunnerBench) -> None:
    child = bench.starts(1, "x")
    bench.runner.start(2, "y")
    bench.runner.start(3, "z")
    bench.runner.cancel(3)
    bench.runner.cancel(1)
    bench.events.clear()

    assert child.written[-1]["request"] == {"subtype": "interrupt"}
    bench.runner.read(TaskLine(1, None))
    assert bench.events == []
    assert len(bench.children) == 2


def test_closing_ends_them_all(bench: RunnerBench) -> None:
    for task in range(1, AT_ONCE + 2):
        bench.runner.start(task, "x")
    bench.runner.close()

    assert len(bench.children) == AT_ONCE
    assert all(child.written[-1]["request"] == {"subtype": "interrupt"} for child in bench.children)


def test_without_the_cli_it_fails_at_once(tmp_path: Path) -> None:
    bench = RunnerBench(tmp_path, cli=None)
    bench.runner.start(1, "x")

    assert bench.events[-1] == TaskEnded(1, False, "Claude Code is not installed.")
