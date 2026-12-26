"""Whether Claude Code is here and signed in, and the scripts that solve each of the two."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence

import pytest

from app.companion.assistant.claude_code import (
    INSTALL_COMMAND,
    ClaudeStatus,
    claude_status,
    install_script,
    open_terminal,
    sign_in_script,
)

CLI = r"C:\Users\Sam O'Neil\my tools\claude.exe"


def _status(answer: str | Exception, commands: list[tuple[str, ...]] | None = None) -> ClaudeStatus:
    def run(command: Sequence[str], _env: Mapping[str, str]) -> str:
        if commands is not None:
            commands.append(tuple(command))
        if isinstance(answer, Exception):
            raise answer
        return answer

    return claude_status(find=lambda _env: CLI, run=run, environ={})


def test_without_the_program_it_is_missing_and_nothing_runs() -> None:
    def run(_command: Sequence[str], _env: Mapping[str, str]) -> str:
        raise AssertionError("nothing to run")

    assert claude_status(find=lambda _env: None, run=run, environ={}) == ClaudeStatus("missing")


@pytest.mark.parametrize(
    ("answer", "state", "plan"),
    [
        ('{"loggedIn": false}', "signed_out", ""),
        ('{"loggedIn": true, "subscriptionType": "max"}', "ready", "max"),
        ('{"loggedIn": true, "subscriptionType": null}', "ready", ""),
        ('{"loggedIn": true}', "ready", ""),
        ("Usage: claude auth", "unknown", ""),
        ('["loggedIn"]', "unknown", ""),
        ("{}", "unknown", ""),
        (OSError("gone"), "unknown", ""),
        (subprocess.TimeoutExpired("claude", 20), "unknown", ""),
    ],
)
def test_its_answer_tells_the_state(answer: str | Exception, state: str, plan: str) -> None:
    told = _status(answer)
    assert (told.state, told.plan, told.cli) == (state, plan, CLI)


def test_it_asks_with_the_documented_command() -> None:
    commands: list[tuple[str, ...]] = []
    _status("{}", commands)
    assert commands == [(CLI, "auth", "status")]


def test_the_scripts_quote_their_paths_and_the_installer_signs_in_afterwards() -> None:
    assert sign_in_script(CLI).startswith(r"& 'C:\Users\Sam O''Neil\my tools\claude.exe' auth login;")
    script = install_script()
    assert INSTALL_COMMAND in script
    assert script.index(INSTALL_COMMAND) < script.index("auth login")


@pytest.mark.skipif(sys.platform != "win32" or not shutil.which("powershell.exe"), reason="needs Windows PowerShell")
@pytest.mark.parametrize("script", [sign_in_script(CLI), install_script()], ids=["sign_in", "install"])
def test_powershell_can_read_the_scripts(script: str) -> None:
    parse = (
        "$errors = $null; [void][System.Management.Automation.Language.Parser]::ParseInput("
        "$env:SCRIPT_TO_PARSE, [ref]$null, [ref]$errors); $errors.Count; $errors | ForEach-Object Message"
    )
    done = subprocess.run(
        ["powershell.exe", "-NoLogo", "-NoProfile", "-Command", parse],
        env={**os.environ, "SCRIPT_TO_PARSE": script},
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    assert done.stdout.split() == ["0"], done.stdout


def test_a_terminal_is_only_opened_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(OSError, match="Windows"):
        open_terminal("exit")
