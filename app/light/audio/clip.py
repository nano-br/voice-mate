"""The last seconds of clean audio, addressed by absolute sample position."""

from __future__ import annotations

import numpy as np

from app.light.audio.resample import Audio

RATE = 16000


class ClipBuffer:
    """A sliding window over an endless stream: `end` keeps counting, old samples are dropped."""

    def __init__(self, seconds: float = 60.0) -> None:
        self._data: Audio = np.zeros(int(seconds * RATE) * 2, np.float32)
        self._keep = int(seconds * RATE)
        self._used = 0
        self._first = 0  # absolute position of `_data[0]`

    @property
    def end(self) -> int:
        return self._first + self._used

    @property
    def start(self) -> int:
        """The oldest position that can still be read."""
        return max(self._first, self.end - self._keep)

    def append(self, block: Audio) -> None:
        if self._used + len(block) > len(self._data):
            kept = self._data[self._used - self._keep : self._used].copy()
            self._first += self._used - self._keep
            self._data[: self._keep] = kept
            self._used = self._keep
        self._data[self._used : self._used + len(block)] = block
        self._used += len(block)

    def read(self, start: int, end: int) -> Audio:
        """A copy of [start, end), clamped to what is still there."""
        first = max(start, self.start) - self._first
        last = min(end, self.end) - self._first
        return self._data[first : max(first, last)].copy()
