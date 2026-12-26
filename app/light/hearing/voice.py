"""Is someone speaking? Silero VAD over clean audio, and a gate that ignores blips.

The gate only follows speech: what a pause means is decided by the listener (listener.py).
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np

from app.light.audio.resample import Audio
from app.light.runtime import session

WINDOW: Final = 512  # samples Silero looks at: 32 ms
_CONTEXT: Final = 64  # samples of the window before it that go with each one


@dataclass(frozen=True)
class VoiceWindow:
    end: int  # absolute position of its last sample
    voice: float  # probability of speech


class VoiceDetector:
    """Silero VAD: feed blocks of any size, get a probability for every 32 ms."""

    def __init__(self, model: Path) -> None:
        self._session = session(model, threads=1)
        self._rate = np.array(16000, np.int64)
        self._pending: list[Audio] = []
        self._waiting = 0
        self._position = 0
        self.reset()

    def reset(self) -> None:
        self._state = np.zeros((2, 1, 128), np.float32)
        self._context: Audio = np.zeros(_CONTEXT, np.float32)

    def restart(self) -> None:
        """Another stream: positions count from zero again."""
        self._pending, self._waiting, self._position = [], 0, 0
        self.reset()

    def push(self, block: Audio) -> Iterator[VoiceWindow]:
        self._pending.append(block)
        self._waiting += len(block)
        if self._waiting < WINDOW:
            return
        audio = np.concatenate(self._pending)
        while len(audio) >= WINDOW:
            window, audio = audio[:WINDOW], audio[WINDOW:]
            self._position += WINDOW
            yield VoiceWindow(self._position, self._score(window))
        self._pending = [audio] if len(audio) else []
        self._waiting = len(audio)

    def _score(self, window: Audio) -> float:
        audio = np.concatenate([self._context, window])[None].astype(np.float32)
        self._context = window[-_CONTEXT:]
        inputs = {"input": audio, "state": self._state, "sr": self._rate}
        out, self._state = self._session.run(None, inputs)
        return float(np.asarray(out).reshape(-1)[0])


class SpeechGate:
    """Hysteresis over the probabilities: two voiced windows in three open it, a clearly silent
    one closes it. All positions are absolute samples."""

    def __init__(self, on: float = 0.5, off: float = 0.35) -> None:
        self.on = on
        self.off = off
        self._recent: deque[VoiceWindow] = deque(maxlen=3)
        self.reset()

    def reset(self) -> None:
        self._recent.clear()
        self.active = False
        self.run_start = 0  # where the current run of speech began
        self.voice_end = 0  # end of the last voiced window
        self.voiced = 0  # voiced samples in the current run

    def push(self, window: VoiceWindow) -> None:
        voiced = window.voice >= (self.off if self.active else self.on)
        self._recent.append(window)
        if self.active:
            if voiced:
                self.voice_end = window.end
                self.voiced += WINDOW
            else:
                self.active = False
            return
        loud = [recent for recent in self._recent if recent.voice >= self.on]
        if len(loud) >= 2:
            self.active = True
            self.run_start = loud[0].end - WINDOW
            self.voice_end = window.end
            self.voiced = len(loud) * WINDOW
            self._recent.clear()

    def quiet(self, position: int) -> int:
        """Samples since the last voiced window."""
        return 0 if self.active else max(0, position - self.voice_end)
