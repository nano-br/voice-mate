"""A voice with some of what it says ready.

Making the shortest word takes the voice about a third of a second. Openers, greetings and the words that fill a
silence are always the same ones, and nobody should wait for them.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Final

from app.light.speaking.synthesizer import Saying, Synthesizer
from app.protocol.live import Mood, SpokenName

_NO_HURRY: Final = 10.0  # seconds to make it in: as well as the voice can


class ReadyVoice:
    def __init__(self, voice: Synthesizer) -> None:
        self._voice = voice
        self._ready: dict[tuple[str, str], Saying] = {}

    def tune(self, voice: int, speed: float, size: float, names: tuple[SpokenName, ...] = ()) -> None:
        self._ready.clear()  # they were in the voice of before
        self._voice.tune(voice, speed, size, names)

    def rehearse(self, text: str, language: str, mood: Mood) -> None:
        """From now on it can say this at once, whatever the mood it is asked in."""
        if (language, text) not in self._ready:
            saying = self._voice.speak(text, language, mood, _NO_HURRY)
            self._ready[language, text] = replace(saying, sound=tuple(saying.sound))

    def speak(self, text: str, language: str, mood: Mood = "", ahead: float = 0.0) -> Saying:
        return self._ready.get((language, text)) or self._voice.speak(text, language, mood, ahead)
