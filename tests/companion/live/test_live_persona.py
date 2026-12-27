"""The companion's own character, and the one the person gave it."""

import threading
import time
from collections.abc import Callable
from pathlib import Path

from app.companion.contract import AssistantSettings
from app.companion.live import prompts
from app.companion.live.persona import OWN, SUMMARIZE, WHOLE, Persona
from app.companion.live.talker import summarizer


def written(path: Path, text: str) -> AssistantSettings:
    path.write_text(text, encoding="utf-8")
    return AssistantSettings(personality_source="file", personality_file=str(path))


def wait_for(condition: Callable[[], object]) -> None:
    until = time.monotonic() + 2
    while not condition():
        assert time.monotonic() < until
        time.sleep(0.01)


def test_with_nothing_chosen_the_talker_is_given_its_own_character() -> None:
    brief = prompts.system_prompt("Ruby", "pt")
    assert OWN in brief
    assert "Obsidian" not in brief


def test_the_persons_character_takes_the_place_of_its_own() -> None:
    brief = prompts.system_prompt("Ruby", "pt", persona="Dry and formal.")
    assert "Dry and formal." in brief
    assert OWN not in brief


def test_a_short_one_is_read_whole_and_nothing_is_asked(tmp_path: Path) -> None:
    asked: list[str] = []
    persona = Persona(tmp_path / "persona.json", lambda text: asked.append(text) or "x")
    assert persona.text(written(tmp_path / "mine.md", "Poetic.")) == "Poetic."
    assert persona.text(AssistantSettings()) == ""
    assert not asked


def test_a_long_one_is_summarised_once_and_again_when_it_changes(tmp_path: Path) -> None:
    asked: list[str] = []
    done = threading.Event()

    def summarize(text: str) -> str:
        asked.append(text)
        done.wait(2)
        return f"summary {len(asked)}"

    cache = tmp_path / "persona.json"
    persona = Persona(cache, summarize)
    settings = written(tmp_path / "mine.md", "a" * 6000)

    assert persona.text(settings) == "a" * WHOLE  # the beginning, while it is made
    assert persona.text(settings) == "a" * WHOLE
    done.set()
    wait_for(cache.exists)
    wait_for(lambda: persona.text(settings) == "summary 1")
    assert Persona(cache, summarize).text(settings) == "summary 1"
    assert len(asked) == 1

    changed = written(tmp_path / "mine.md", "b" * 6000)
    assert persona.text(changed) == "b" * WHOLE
    wait_for(lambda: persona.text(changed) == "summary 2")


def test_without_a_summary_the_beginning_stays(tmp_path: Path) -> None:
    cache = tmp_path / "persona.json"
    persona = Persona(cache, lambda _text: "")
    settings = written(tmp_path / "mine.md", "a" * 6000)
    for _ in range(3):
        assert persona.text(settings) == "a" * WHOLE
    assert not cache.exists()


class Answering:
    def __init__(self, command: list[str], cwd: Path, env: dict[str, str]) -> None:
        self.command, self.asked, self._lines = command, "", ["shorter\n"]

    def write_line(self, line: str) -> None:
        self.asked = line

    def read_line(self) -> str | None:
        return self._lines.pop() if self._lines else None

    def close_stdin(self) -> None: ...

    def wait(self, timeout: float) -> int | None:
        return 0

    def kill(self) -> None: ...


def test_the_summary_is_asked_of_the_small_model_with_no_tools(tmp_path: Path) -> None:
    children: list[Answering] = []

    def spawn(command: list[str], cwd: Path, env: dict[str, str]) -> Answering:
        children.append(Answering(command, cwd, env))
        return children[-1]

    assert summarizer(tmp_path, spawn=spawn, find=lambda _: "claude")("a long text") == "shorter"
    (child,) = children
    assert child.asked == "a long text"
    assert child.command[child.command.index("--tools") + 1] == ""
    assert (tmp_path / ".summary.md").read_text(encoding="utf-8") == SUMMARIZE
    assert summarizer(tmp_path, spawn=spawn, find=lambda _: None)("a long text") == ""
