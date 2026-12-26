"""The persistent child that answers: what waits, what is interrupted, and what happens when it dies."""

from __future__ import annotations

import json
import queue
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from live_bench import ScriptedChild

from app.companion.live.talker import (
    SILENT_S,
    STUCK_S,
    Finished,
    Talker,
    TalkerDown,
    TalkerEvent,
    TalkerLine,
    TalkerTrouble,
    Wrote,
)


class TalkerBench:
    def __init__(self, folder: Path, *, cli: str | None = "claude") -> None:
        self.now = 100.0
        self.children: list[ScriptedChild] = []
        self.events: list[TalkerEvent] = []
        self.system = "be kind"
        self._lines: queue.Queue[TalkerLine] = queue.Queue()
        environ: Mapping[str, str] = {"PATH": "x", "CLAUDE_CODE_ENTRYPOINT": "somebody else"}

        def spawn(command: list[str], cwd: Path, env: dict[str, str]) -> ScriptedChild:
            self.children.append(ScriptedChild(command, cwd, env))
            return self.children[-1]

        self.talker = Talker(
            self._lines.put,
            self.events.append,
            folder,
            lambda: self.now,
            brief=lambda: self.system,
            model=lambda: "haiku",
            spawn=spawn,
            environ=environ,
            find=lambda _environ: cli,
        )

    @property
    def child(self) -> ScriptedChild:
        return self.children[-1]

    def comes(self, *lines: dict[str, Any] | str | None) -> list[TalkerEvent]:
        """The child writes these lines; the events they brought."""
        before = len(self.events)
        child = self.child
        for line in lines:
            sent = json.dumps(line) if isinstance(line, dict) else line
            child.put(sent)
            while (came := self._lines.get(timeout=2)).text != sent:
                self.talker.read(came)  # the end of the one before
            self.talker.read(came)
        return self.events[before:]


def text(words: str) -> dict[str, Any]:
    delta = {"type": "text_delta", "text": words}
    return {"type": "stream_event", "event": {"type": "content_block_delta", "delta": delta}}


def done(error: str = "") -> dict[str, Any]:
    return {"type": "result", "is_error": bool(error), "result": error}


@pytest.fixture
def bench(tmp_path: Path) -> TalkerBench:
    """Awake, and its first message already answered."""
    bench = TalkerBench(tmp_path / "talker")
    assert bench.talker.wake()
    assert bench.child.asked == ["[listening] ..."]
    bench.comes(done())
    bench.child.written.clear()
    bench.events.clear()
    return bench


def test_it_starts_without_tools_or_traces_of_another_session(bench: TalkerBench) -> None:
    command = bench.child.command

    assert command[:2] == ["claude", "-p"]
    assert command[command.index("--tools") + 1] == ""
    assert bench.child.brief == "be kind"
    assert "be kind" not in command  # other programs can read the command line
    assert bench.child.brief_file.exists()
    bench.comes({"type": "system", "subtype": "init"})
    assert not bench.child.brief_file.exists()
    assert "--no-session-persistence" in command
    assert bench.child.env["MAX_THINKING_TOKENS"] == "0"
    assert "CLAUDE_CODE_ENTRYPOINT" not in bench.child.env
    assert bench.child.cwd.is_dir()


def test_an_answer_comes_in_pieces_and_ends(bench: TalkerBench) -> None:
    bench.talker.answer(3, "[go] oi")

    assert bench.child.asked == ["[go] oi"]
    assert bench.comes(text("Oi! "), text("Tudo bem?"), done()) == [
        Wrote(3, "Oi! "),
        Wrote(3, "Tudo bem?"),
        Finished(3),
    ]


def test_sentences_said_while_it_takes_notes_go_together_in_the_next_message(bench: TalkerBench) -> None:
    for sentence in ("Marca com o pessoal.", "Pode ser quinta.", "Às dez."):
        bench.talker.listen(sentence)

    assert bench.child.asked == ["[listening] Marca com o pessoal."]
    assert bench.comes(text("+ reunião"), done()) == [Wrote(0, "+ reunião"), Finished(0)]
    assert bench.child.asked[1:] == ["[listening] Pode ser quinta. Às dez."]


def test_an_answer_does_not_wait_for_the_notes(bench: TalkerBench) -> None:
    bench.talker.listen("Marca com o pessoal.")
    bench.talker.listen("Pode ser quinta.")
    bench.talker.answer(1, "[go] Marca com o pessoal. Pode ser quinta.")

    assert bench.child.interrupts == 1
    assert bench.comes(text("+ reu"), done("interrupted")) == [Finished(0, stopped=True)]
    assert bench.child.asked[1:] == ["[go] Marca com o pessoal. Pode ser quinta."]


def test_only_the_last_question_is_answered(bench: TalkerBench) -> None:
    bench.talker.answer(1, "[go] um")
    bench.talker.answer(2, "[go again] um dois")
    bench.talker.answer(3, "[go again] um dois três")

    assert bench.child.interrupts == 1
    bench.comes(done("interrupted"))
    assert bench.child.asked == ["[go] um", "[go again] um dois três"]


def test_stopping_an_answer_leaves_the_notes_alone(bench: TalkerBench) -> None:
    bench.talker.listen("Marca com o pessoal.")
    bench.talker.stop_answering()
    assert bench.child.interrupts == 0

    bench.comes(done())
    bench.talker.answer(1, "[go] oi")
    assert not bench.talker.stop_answering()
    assert bench.child.interrupts == 1
    assert bench.comes(text("Oi!"), done("interrupted")) == [Finished(1, stopped=True)]


def test_it_tells_when_an_answer_was_stopped_before_it_was_asked(bench: TalkerBench) -> None:
    bench.talker.listen("Marca com o pessoal.")
    bench.talker.answer(1, "[go] Marca com o pessoal.")  # the notes are still being stopped

    assert bench.talker.stop_answering()
    assert bench.comes(done("interrupted")) == [Finished(0, stopped=True)]
    assert bench.child.asked == ["[listening] Marca com o pessoal."]


def test_waking_it_twice_is_harmless(bench: TalkerBench) -> None:
    assert bench.talker.wake()

    assert len(bench.children) == 1
    assert bench.child.asked == []


@pytest.mark.parametrize(
    ("error", "trouble"),
    [
        ("Invalid API key · Please run /login", "signed_out"),
        ("You've hit your session limit", "limit"),
        ("Unable to connect to API (ENOTFOUND)", "offline"),
        ("Something else", "broken"),
    ],
)
def test_a_failure_says_what_is_wrong(bench: TalkerBench, error: str, trouble: str) -> None:
    bench.talker.answer(1, "[go] oi")

    down, finished = bench.comes(done(error))

    assert isinstance(down, TalkerDown)
    assert down.trouble == trouble
    assert finished == Finished(1)


@pytest.mark.parametrize(("status", "trouble"), [(None, "offline"), (529, "broken"), (401, "signed_out")])
def test_a_question_without_connection_is_not_tried_for_minutes(
    bench: TalkerBench, status: int | None, trouble: TalkerTrouble
) -> None:
    def retry(attempt: int) -> dict[str, Any]:
        return {"type": "system", "subtype": "api_retry", "attempt": attempt, "error_status": status}

    bench.talker.listen("Então eu queria")
    assert bench.comes(retry(1), retry(2), retry(3), done()) == [Finished(0)]  # the notes can wait

    bench.talker.answer(1, "[go] oi")
    assert bench.comes(retry(1)) == []
    down, finished = bench.comes(retry(2), retry(3), done("interrupted"))

    assert isinstance(down, TalkerDown) and down.trouble == trouble
    assert finished == Finished(1, stopped=True)
    assert bench.child.interrupts == 1


def test_a_question_starts_it_when_it_is_closed(bench: TalkerBench) -> None:
    bench.talker.close()
    bench.talker.answer(1, "[go] oi")

    assert len(bench.children) == 2
    assert bench.child.asked == ["[go] oi"]
    assert bench.comes(text("Oi!"), done()) == [Wrote(1, "Oi!"), Finished(1)]


def test_without_the_cli_it_says_so(tmp_path: Path) -> None:
    bench = TalkerBench(tmp_path, cli=None)

    assert not bench.talker.wake()
    bench.talker.answer(1, "[go] oi")
    assert bench.events == [TalkerDown("no_cli"), TalkerDown("no_cli")]


def test_a_child_that_dies_is_replaced_and_asked_again(bench: TalkerBench) -> None:
    bench.talker.answer(1, "[go] oi")
    bench.system = "be kind. The conversation so far: nothing"

    assert bench.comes(None) == []
    assert len(bench.children) == 2
    assert bench.child.brief == bench.system
    assert bench.child.asked == ["[go] oi"]
    assert bench.comes(text("Oi!"), done()) == [Wrote(1, "Oi!"), Finished(1)]


def test_an_answer_that_was_being_spoken_is_not_started_again(bench: TalkerBench) -> None:
    bench.talker.answer(1, "[go] oi")

    assert bench.comes(text("Oi! Eu"), None) == [Wrote(1, "Oi! Eu"), Finished(1, stopped=True)]
    assert bench.child.asked == []


def test_children_that_die_in_a_row_are_a_trouble(bench: TalkerBench) -> None:
    bench.talker.answer(1, "[go] oi")

    assert [bench.comes(None) for _ in range(3)] == [[], [], [TalkerDown("broken")]]
    assert not bench.talker.running
    assert len(bench.children) == 3


def test_a_child_that_does_not_stop_is_replaced(bench: TalkerBench) -> None:
    bench.talker.answer(1, "[go] oi")
    bench.talker.answer(2, "[go again] oi, tudo bem")

    bench.now += STUCK_S / 2
    bench.talker.tick()
    assert len(bench.children) == 1

    bench.now += STUCK_S
    bench.talker.tick()
    assert len(bench.children) == 2
    assert bench.child.asked == ["[go again] oi, tudo bem"]


def test_a_child_that_says_nothing_is_replaced(bench: TalkerBench) -> None:
    bench.talker.answer(1, "[go] oi")

    bench.now += SILENT_S + 1
    bench.talker.tick()

    assert len(bench.children) == 2
    assert bench.child.asked == ["[go] oi"]


def test_a_child_that_goes_silent_in_the_middle_is_replaced(bench: TalkerBench) -> None:
    bench.talker.answer(1, "[go] conta uma história")
    for _ in range(3):  # slow, but it is writing
        bench.now += SILENT_S - 1
        bench.comes(text("Era uma vez "))
        bench.talker.tick()
    assert len(bench.children) == 1

    bench.now += SILENT_S + 1
    bench.talker.tick()

    assert len(bench.children) == 2
    assert bench.events[-1] == Finished(1, stopped=True)
    assert bench.child.asked == []


def test_lines_of_the_child_before_are_ignored(bench: TalkerBench) -> None:
    bench.talker.answer(1, "[go] oi")
    bench.now += SILENT_S + 1
    bench.talker.tick()

    bench.talker.read(TalkerLine(1, json.dumps(text("Tarde demais"))))
    bench.talker.read(TalkerLine(1, None))

    assert bench.events == []
    assert len(bench.children) == 2


def test_what_is_not_an_event_is_only_logged(bench: TalkerBench) -> None:
    bench.talker.answer(1, "[go] oi")

    assert bench.comes("(node:1) Warning: something", "[1, 2]", {"type": "system", "subtype": "init"}) == []


def test_a_deaf_child_does_not_break_the_conversation(bench: TalkerBench) -> None:
    bench.child.deaf = True

    bench.talker.answer(1, "[go] oi")

    assert bench.comes(None) == []
    assert bench.child.asked == ["[go] oi"]


def test_closing_ends_the_child(bench: TalkerBench) -> None:
    bench.talker.listen("Marca com o pessoal.")
    bench.talker.close()

    assert not bench.talker.running
    bench.talker.listen("Ninguém ouve.")
    assert bench.child.asked == ["[listening] Marca com o pessoal."]
