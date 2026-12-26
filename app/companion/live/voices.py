"""The voices the companion can have, and the pack of models each one comes in.

One pack speaks thirty-one languages, and its Portuguese is the one of Portugal. The other learned with people from
Brazil, and speaks only that: in Portuguese it is the one that is used.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from app.companion.contract import LiveVoice
from app.modelstore.catalog import PackId


@dataclass(frozen=True)
class Voice:
    pack: PackId
    speaker: int  # in the pack
    pitch: int  # in Hz, measured in a sentence
    speed: float = 1.0


VOICES: Final[Mapping[LiveVoice, Voice]] = {
    "beatriz": Voice("voice-pt", 0, 208),
    "beatriz-calm": Voice("voice-pt", 1, 202),
    "beatriz-lively": Voice("voice-pt", 2, 207),
    "1": Voice("voice", 1, 218, speed=1.05),
    "2": Voice("voice", 3, 218, speed=1.05),
    "3": Voice("voice", 0, 207, speed=1.05),
    "4": Voice("voice", 2, 183, speed=1.05),
    "5": Voice("voice", 5, 182, speed=1.05),
    "6": Voice("voice", 4, 172, speed=1.05),
    "7": Voice("voice", 8, 131, speed=1.05),
    "8": Voice("voice", 7, 114, speed=1.05),
    "9": Voice("voice", 6, 105, speed=1.05),
    "10": Voice("voice", 9, 98, speed=1.05),
}
_PACKS: Final[Mapping[str, PackId]] = {"pt": "voice-pt"}


def voices_of(language: str) -> tuple[LiveVoice, ...]:
    """The ones that speak it, the usual one first."""
    pack = _PACKS.get(language, "voice")
    return tuple(name for name, voice in VOICES.items() if voice.pack == pack)


def voice_of(choice: LiveVoice, language: str) -> LiveVoice:
    """The chosen one if it speaks `language`, else the usual one."""
    able = voices_of(language)
    return choice if choice in able else able[0]
