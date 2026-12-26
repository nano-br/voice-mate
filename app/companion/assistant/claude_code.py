"""Is Claude Code on this computer, and signed in? And what solves each of the two.

VoiceMate never asks for a password or a key: installing and signing in happen in a terminal window
that the person sees, with the commands Claude Code itself documents.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final, Literal

from app.companion.assistant.own_session import find_cli, scrubbed_env
from app.i18n import _

log = logging.getLogger(__name__)

ClaudeState = Literal[
    "missing",
    "signed_out",
    "ready",
    "unknown",  # it is there, but too old to say whether somebody is signed in
]
# https://code.claude.com/docs/en/setup
INSTALL_COMMAND: Final = "irm https://claude.ai/install.ps1 | iex"
_INSTALLED: Final = r"$env:USERPROFILE\.local\bin\claude.exe"
_STATUS_S: Final = 20.0

Run = Callable[[Sequence[str], Mapping[str, str]], str]


@dataclass(frozen=True)
class ClaudeStatus:
    state: ClaudeState
    plan: str = ""  # "pro", "max"...; "" when it is not a subscription
    cli: str = ""


def _run(command: Sequence[str], env: Mapping[str, str]) -> str:
    done = subprocess.run(
        list(command),
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=_STATUS_S,
        env=dict(env),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # only on Windows
        check=False,  # it ends with 1 when nobody is signed in
    )
    return done.stdout.decode("utf-8", "replace")


def claude_status(
    find: Callable[[Mapping[str, str]], str | None] = find_cli,
    run: Run = _run,
    environ: Mapping[str, str] | None = None,
) -> ClaudeStatus:
    """BLOCKING, about a second."""
    env = scrubbed_env(os.environ if environ is None else environ)
    cli = find(env)
    if cli is None:
        return ClaudeStatus("missing")
    try:
        body = json.loads(run((cli, "auth", "status"), env))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        log.info("Claude Code does not say whether it is signed in: %s", error)
        return ClaudeStatus("unknown", cli=cli)
    if not isinstance(body, dict) or "loggedIn" not in body:
        return ClaudeStatus("unknown", cli=cli)
    if not body["loggedIn"]:
        return ClaudeStatus("signed_out", cli=cli)
    return ClaudeStatus("ready", str(body.get("subscriptionType") or ""), cli)


def sign_in_script(cli: str) -> str:
    """For PowerShell. The window closes by itself unless something went wrong."""
    return f"& {_quoted(cli)} auth login; if ($LASTEXITCODE) {{ {_wait()} }}"


def install_script() -> str:
    """Installs and goes on to the sign-in. The installer has a process of its own: it may end it."""
    return (
        f"powershell.exe -NoLogo -NoProfile -Command {_quoted(INSTALL_COMMAND)}; "
        f'$claude = "{_INSTALLED}"; '
        "if (Test-Path $claude) { & $claude auth login; $done = -not $LASTEXITCODE }; "
        f"if (-not $done) {{ {_wait()} }}"
    )


def open_terminal(script: str) -> None:
    """A terminal window of its own, for the person to follow. Raises OSError."""
    if sys.platform != "win32":
        raise OSError("only on Windows")
    subprocess.Popen(
        ["powershell.exe", "-NoLogo", "-NoProfile", "-Command", script],
        env=scrubbed_env(os.environ),
        creationflags=subprocess.CREATE_NEW_CONSOLE,
    )


def _wait() -> str:
    return f"Read-Host {_quoted(_('Press Enter to close'))}"


def _quoted(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"
