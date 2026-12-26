"""Pairs every microphone block with what the loudspeaker was playing at that moment.

Both streams arrive in real time from different devices. The echo canceller finds the delay
between them on its own, as long as the reference never comes after its echo: so the microphone
waits a little and the reference is used as soon as it is due. WASAPI loopback sends nothing while
nothing plays, so a missing reference block is silence. When it was only late, it goes to a later
microphone block than its own, and so does every one after it: what is always left waiting shows
that, and is dropped.
"""

from __future__ import annotations

from collections import deque
from typing import Final

import numpy as np

from app.light.audio.resample import Audio

HOLD_BLOCKS: Final = 3  # the microphone waits 30 ms
_SPARE: Final = 2  # reference blocks that may always be waiting, for when one is late
_WATCHED: Final = 50  # half a second tells what is always waiting from a burst
_MAX_BACKLOG: Final = 100  # a second of it: the microphone stopped


class ReferenceAligner:
    def __init__(self, block: int = 160, hold: int = HOLD_BLOCKS) -> None:
        self._silence: Audio = np.zeros(block, np.float32)
        self._hold = hold
        self._microphone: deque[Audio] = deque()
        self._reference: deque[Audio] = deque(maxlen=_MAX_BACKLOG)
        self._fewest = _MAX_BACKLOG  # left waiting since the last look
        self._watched = 0

    def push_reference(self, block: Audio) -> None:
        self._reference.append(block)

    def push_microphone(self, block: Audio) -> tuple[Audio, Audio] | None:
        """The microphone block that is due and its reference; None while the first ones wait."""
        self._microphone.append(block)
        if len(self._microphone) <= self._hold:
            return None
        reference = self._reference.popleft() if self._reference else self._silence
        self._keep_up()
        return self._microphone.popleft(), reference

    def _keep_up(self) -> None:
        self._fewest = min(self._fewest, len(self._reference))
        self._watched += 1
        if self._watched == _WATCHED:
            for _ in range(self._fewest - _SPARE):
                self._reference.popleft()
            self._fewest, self._watched = _MAX_BACKLOG, 0
