"""Where the companion keeps its files (docs/companion-app.md, "Settings" and "Supervisor").

Windows: settings in %APPDATA%\\VoiceMate; logs, rendered cues and the Not copied list
(pending.json) in %LOCALAPPDATA%\\VoiceMate.
Linux: settings in ~/.config/voicemate; logs and pending.json in
${XDG_STATE_HOME:-~/.local/state}/voicemate, cues in ~/.cache/voicemate/cues (XDG
variables honored).

The environment variable always wins, and the home directory is only looked up when it
is missing: a process started without USERPROFILE/HOME (PowerShell
`Start-Process -UseNewEnvironment`) still finds %APPDATA% and %LOCALAPPDATA%. With
neither available, `DataDirError` names what to set instead of a bare
"Could not determine home directory".
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from pathlib import Path

SETTINGS_FILE_NAME = "companion.toml"
ENGINE_LOG_NAME = "engine.log"
COMPANION_LOG_NAME = "companion.log"
PENDING_FILE_NAME = "pending.json"
ASSISTANT_DIR_NAME = "assistant"
ASSISTANT_STATE_NAME = "assistant-session.json"
ASSISTANT_CONVERSATIONS_DIR_NAME = "assistant-conversations"
ASSISTANT_INBOX_NAME = "assistant-inbox.json"
ASSISTANT_PERSONALITY_NAME = "assistant-personality.md"
ASSISTANT_PENDING_NAME = "assistant-waiting.json"
ASSISTANT_INSTRUCTIONS_NAME = "assistant-instructions.json"
DESKTOP_PROFILE_DIR_NAME = "desktop-profile"
MODELS_DIR_NAME = "models"
LIVE_DIR_NAME = "live"
LIVE_PHRASES_NAME = "wake-phrases.json"
LIGHT_ENGINE_LOG_NAME = "light-engine.log"


class DataDirError(RuntimeError):
    """Neither the folder's environment variable nor a home directory is available.

    `variable` is the folder's variable (APPDATA, LOCALAPPDATA, XDG_*), `home_variable`
    what gives the home directory (USERPROFILE on Windows, HOME elsewhere): the UI builds
    its translated message from them (the exception text is English, for the log)."""

    def __init__(self, variable: str, home_variable: str) -> None:
        super().__init__(
            f"Cannot locate the VoiceMate data folder: {variable} is not set and the home directory "
            f"is unknown. Set {variable} or {home_variable} in the environment that starts VoiceMate."
        )
        self.variable = variable
        self.home_variable = home_variable


def home_dir() -> Path | None:
    """The user's home directory, or None when the OS cannot tell (no USERPROFILE/HOME)."""
    try:
        return Path.home()
    except RuntimeError:
        return None


def _env_dir(name: str, fallback: Callable[[Path], Path]) -> Path:
    """`$name` when set, else `fallback(home)`. The home directory is only looked up
    when the variable is missing, so it never breaks a path the variable already gives."""
    value = os.environ.get(name, "").strip()
    if value:
        return Path(value)
    home = home_dir()
    if home is None:
        raise DataDirError(name, "USERPROFILE" if sys.platform == "win32" else "HOME")
    return fallback(home)


def config_dir() -> Path:
    if sys.platform == "win32":
        return _env_dir("APPDATA", lambda home: home / "AppData" / "Roaming") / "VoiceMate"
    return _env_dir("XDG_CONFIG_HOME", lambda home: home / ".config") / "voicemate"


def settings_path() -> Path:
    return config_dir() / SETTINGS_FILE_NAME


def state_dir() -> Path:
    """Per-user local data that is not settings: logs and the Not copied list."""
    if sys.platform == "win32":
        return _env_dir("LOCALAPPDATA", lambda home: home / "AppData" / "Local") / "VoiceMate"
    return _env_dir("XDG_STATE_HOME", lambda home: home / ".local" / "state") / "voicemate"


def logs_dir() -> Path:
    return state_dir() / "logs"


def cues_dir() -> Path:
    if sys.platform == "win32":
        return state_dir() / "cues"
    return _env_dir("XDG_CACHE_HOME", lambda home: home / ".cache") / "voicemate" / "cues"


def engine_log_path() -> Path:
    return logs_dir() / ENGINE_LOG_NAME


def companion_log_path() -> Path:
    return logs_dir() / COMPANION_LOG_NAME


def pending_path() -> Path:
    """The Not copied list (transcription text): see app/companion/pending_store.py."""
    return state_dir() / PENDING_FILE_NAME


def assistant_cwd() -> Path:
    """The stable working directory of the assistant's Claude Code session (a resume only
    finds the conversation again from the same directory)."""
    return state_dir() / ASSISTANT_DIR_NAME


def assistant_state_path() -> Path:
    """Which Claude Code session is the assistant's: see app/companion/assistant/own_session.py."""
    return state_dir() / ASSISTANT_STATE_NAME


def assistant_conversations_dir() -> Path:
    """The conversations the assistant opens itself: see app/companion/assistant/conversations.py."""
    return state_dir() / ASSISTANT_CONVERSATIONS_DIR_NAME


def assistant_inbox_path() -> Path:
    """Answers held for "Hear what's ready": see app/companion/assistant/inbox.py."""
    return state_dir() / ASSISTANT_INBOX_NAME


def assistant_pending_path() -> Path:
    """The assistant's "Waiting for" list, kept across restarts: see app/companion/assistant/service.py."""
    return state_dir() / ASSISTANT_PENDING_NAME


def assistant_instructions_path() -> Path:
    """The person's standing instructions to the assistant: see app/companion/assistant/instructions.py."""
    return state_dir() / ASSISTANT_INSTRUCTIONS_NAME


def assistant_personality_path() -> Path:
    """The personality the person writes in the Assistant tab (personality source "custom")."""
    return state_dir() / ASSISTANT_PERSONALITY_NAME


def desktop_profile_dir() -> Path:
    """The downloaded and imported Claude Desktop profiles: see app/companion/win/desktop_profile.py."""
    return state_dir() / DESKTOP_PROFILE_DIR_NAME


def models_dir() -> Path:
    """The downloaded speech and voice models of the light engine: see app/modelstore."""
    return state_dir() / MODELS_DIR_NAME


def live_dir() -> Path:
    """The working directory of the Claude Code processes of a live conversation: see app/companion/live."""
    return state_dir() / LIVE_DIR_NAME


def live_phrases_path() -> Path:
    """The phrases that call the companion, recorded by the person: see app/companion/live/wakewords.py."""
    return state_dir() / LIVE_PHRASES_NAME


def live_memory_path() -> Path:
    """What the companion remembers of earlier conversations: see app/companion/live/memory.py."""
    return state_dir() / "live-memory.json"


def light_engine_log_path() -> Path:
    return logs_dir() / LIGHT_ENGINE_LOG_NAME
