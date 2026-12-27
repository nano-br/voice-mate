"""The person's own folder of notes: optional, and only then heard of."""

from pathlib import Path

from app.companion.contract import AssistantSettings
from app.companion.live import prompts
from app.companion.live.service import notes_folder, writing_in


def test_without_a_folder_nobody_speaks_of_notes_of_theirs(tmp_path: Path) -> None:
    assert notes_folder(AssistantSettings()) == ""
    assert notes_folder(AssistantSettings(obsidian_vault=str(tmp_path / "gone"))) == ""
    assert writing_in("") == ()
    for brief in (prompts.system_prompt("Ruby", "pt"), prompts.worker_brief("Ruby", "pt")):
        assert "folder of their own notes" not in brief
        assert "Their own notes" not in brief


def test_with_a_folder_both_know_and_only_it_is_written_without_asking(tmp_path: Path) -> None:
    folder = notes_folder(AssistantSettings(obsidian_vault=str(tmp_path)))
    assert folder == str(tmp_path)
    assert "folder of their own notes" in prompts.system_prompt("Ruby", "pt", notes=True)
    assert folder in prompts.worker_brief("Ruby", "pt", notes=folder)
    (rule,) = writing_in(folder)
    assert rule.startswith("Edit(//")
    assert rule.endswith("/**)")
    assert "\\" not in rule
