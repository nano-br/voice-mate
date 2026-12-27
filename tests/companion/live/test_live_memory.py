"""Earlier conversations: a few of them, short, on this computer."""

from pathlib import Path

from app.companion.live import prompts
from app.companion.live.memory import KEPT, Memory


def test_a_conversation_kept_again_takes_its_own_place(tmp_path: Path) -> None:
    memory = Memory(tmp_path / "memory.json")
    memory.keep("2026-01-01T10:00:00", ["likes tea"], "They: hi")
    memory.keep("2026-01-01T10:00:00", ["likes coffee"], "They: bye")
    (talk,) = memory.talks()
    assert talk.notes == ["likes coffee"]
    assert "likes coffee" in memory.told(but="")
    assert "2026-01-01 10:00" in memory.told(but="")
    assert memory.told(but=talk.started) == ""


def test_only_the_newest_are_kept_and_what_is_told_is_short(tmp_path: Path) -> None:
    memory = Memory(tmp_path / "memory.json")
    for number in range(KEPT + 3):
        memory.keep(f"2026-01-{number + 1:02}T10:00:00", ["x" * 300] * 30, "y" * 3000)
    assert len(memory.talks()) == KEPT
    assert 0 < len(memory.told(but="")) <= 2100
    memory.forget()
    assert memory.talks() == []
    assert not (tmp_path / "memory.json").exists()


def test_a_file_that_cannot_be_read_is_nothing_remembered(tmp_path: Path) -> None:
    (tmp_path / "memory.json").write_text("{ not json", encoding="utf-8")
    assert Memory(tmp_path / "memory.json").told(but="") == ""


def test_the_talker_is_told_and_can_be_asked_to_forget() -> None:
    brief = prompts.system_prompt("Ruby", "pt", remembered="2026-01-01\n- likes tea")
    assert "likes tea" in brief
    assert "<forget>conversations</forget>" in brief
    assert "<forget>conversations</forget>" not in prompts.system_prompt("Ruby", "pt")
