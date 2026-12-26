"""How much of the loudspeaker the microphone hears, and how much of that is left after removing it."""

from __future__ import annotations

import math
from typing import Final

import numpy as np

from app.light.audio.resample import Audio

_PLAYING: Final = 0.004  # loudness of the reference from which something is really being played
_LEARNING: Final = 100  # blocks (of 10 ms) the echo canceller needs to learn the room
_ENOUGH: Final = 60
_AUDIBLE: Final = 4.0  # times the power of the room's own noise
_SILENCE: Final = 1e-7  # and never less than this


class EchoMeter:
    """Fed with the three sides of every block while something is being played."""

    def __init__(self) -> None:
        self._played = 0
        self._raw: list[float] = []
        self._clean: list[float] = []
        self._room: list[float] = []

    def add(self, microphone: Audio, reference: Audio, clean: Audio) -> None:
        raw = float((microphone**2).mean())
        if math.sqrt(float((reference**2).mean())) < _PLAYING:
            if not self._played:
                self._room.append(raw)
            return
        self._played += 1
        if self._played > _LEARNING:
            self._raw.append(raw)
            self._clean.append(float((clean**2).mean()))

    def result(self) -> tuple[bool, float] | None:
        """Whether the microphone hears it, and the decibels that were removed. None = too short."""
        if len(self._raw) < _ENOUGH:
            return None
        raw, clean = float(np.mean(self._raw)), float(np.mean(self._clean))
        room = float(np.median(self._room)) if self._room else 0.0
        heard = raw > _AUDIBLE * max(room, _SILENCE)
        return heard, round(10 * math.log10((raw + 1e-10) / (clean + 1e-10)), 1)
