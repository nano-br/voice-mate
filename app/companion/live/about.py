"""What the companion knows about VoiceMate: a short card for the talker and the manual for the tasks."""

from __future__ import annotations

from pathlib import Path
from typing import Final

from app.companion.client import COMPANION_VERSION
from app.companion.contract import CompanionSettings, live_hotkeys

_CARD: Final = """\
About VoiceMate, the program you are the voice of (version {version}):
- A free program for Windows, open source. You are {name}, its companion: asked who you are, say your name and that \
you are part of VoiceMate.
- With it they talk with you out loud; you hand tasks to Claude Code on their computer; they dictate and the text is \
ready to paste in any program; it can read answers aloud and follow their Claude Code conversations.
- Speech recognition and your voice run on their computer. Your thinking is Claude, through their own Claude login, \
so it needs the internet.
- Not yet: you do not see their screen on your own, and there is no phone app.
- Shortcuts now: {shortcuts}.
- Claude Code by voice is {claude}: with it on you see, follow and handle their Claude Code conversations; off, say \\
so and offer to turn it on (<set>live.claude_code = on</set>).
- Settings: the VoiceMate icon by the clock, then Settings; the conversation has its own settings in the window.
Never answer that you do not know VoiceMate. What is here or in your settings, answer at once; anything else about \
how it works is a task, and your hands have its manual. Never invent a feature.\
"""


def card(settings: CompanionSettings, name: str) -> str:
    shortcuts = [f"talk with you: {binding.chord}" for binding in live_hotkeys(settings)]
    shortcuts += [f'dictation "{binding.flow}": {binding.chord}' for binding in settings.hotkeys if binding.chord]
    if settings.assistant.mode != "off" and settings.assistant.talk_hotkey:
        shortcuts.append(f"the assistant: {settings.assistant.talk_hotkey}")
    claude = "on" if settings.live.claude_code else "off"
    return _CARD.format(
        version=COMPANION_VERSION, claude=claude, name=name, shortcuts=", ".join(shortcuts) or "none is set"
    )


def manual_folder() -> Path | None:
    """Where the user's manual is: inside the installed program, or in the source tree."""
    companion = Path(__file__).resolve().parents[1]
    for folder in (companion / "manual", companion.parents[1] / "docs"):
        if (folder / "configuration.md").is_file():
            return folder
    return None
