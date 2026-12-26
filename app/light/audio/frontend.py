"""Microphone in, the person's voice out: without what the computer is playing, without noise.

WebRTC's audio processing does the work (echo canceller, noise suppression, high pass filter),
10 ms at a time, for about 1 % of one core.
"""

from __future__ import annotations

from collections import deque
from typing import Final

import numpy as np

from app.light.audio.aligner import HOLD_BLOCKS, ReferenceAligner
from app.light.audio.devices import Block
from app.light.audio.echo_meter import EchoMeter
from app.light.audio.resample import Audio

_RATE: Final = 16000
_BLOCK: Final = 160  # 10 ms, what WebRTC works with
_CLOCK_BLOCKS: Final = 300


class _Regroup:
    """Turns blocks of 10, 20 or 40 ms into blocks of 10 ms."""

    def __init__(self) -> None:
        self._rest: Audio = np.zeros(0, np.float32)

    def push(self, audio: Audio) -> list[Audio]:
        if len(self._rest):
            audio = np.concatenate([self._rest, audio])
        whole = len(audio) // _BLOCK * _BLOCK
        self._rest = audio[whole:]
        return [audio[start : start + _BLOCK] for start in range(0, whole, _BLOCK)]


class FrontEnd:
    def __init__(self, remove_echo: bool = True) -> None:
        from pywebrtc_audio import AudioProcessor

        self._processor = AudioProcessor(
            sample_rate=_RATE,
            echo_cancellation=remove_echo,
            noise_suppression=True,
            high_pass_filter=True,
            stream_delay_ms=0,
        )
        self._aligner = ReferenceAligner(_BLOCK, HOLD_BLOCKS)
        self._microphone, self._reference = _Regroup(), _Regroup()
        self._times: deque[float] = deque()
        self._offsets: deque[float] = deque(maxlen=_CLOCK_BLOCKS)
        self.position = 0  # samples given out so far
        self.meter: EchoMeter | None = None

    def push(self, block: Block) -> list[Audio]:
        """Clean blocks that are ready after this one."""
        if block.source == "loopback":
            for part in self._reference.push(block.audio):
                self._aligner.push_reference(part)
            return []
        ready: list[Audio] = []
        parts = self._microphone.push(block.audio)
        for index, part in enumerate(parts):
            self._times.append(block.at - (len(parts) - 1 - index) * _BLOCK / _RATE)
            pair = self._aligner.push_microphone(part)
            if pair is None:
                continue
            clean = np.asarray(self._processor.process(*pair), np.float32)
            if self.meter is not None:
                self.meter.add(*pair, clean)
            self.position += len(clean)
            self._offsets.append(self._times.popleft() - self.position / _RATE)
            ready.append(clean)
        return ready

    def time_of(self, position: int) -> float:
        """The clock when that sample was said. Blocks are only ever late, never early, so the
        earliest of the last few seconds is the true one."""
        return (min(self._offsets) if self._offsets else 0.0) + position / _RATE
