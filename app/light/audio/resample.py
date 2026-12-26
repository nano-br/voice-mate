"""Sample rate conversion for a live stream: one small matrix product per block.

Devices run at 44.1, 48 or 96 kHz, recognition at 16 kHz and the voice at 44.1 kHz. A block of
10 ms is a whole number of samples in all of them, so every block goes through the same
precomputed windowed sinc matrix: no state besides the last samples, no drift, any ratio.
"""

from __future__ import annotations

from typing import Final

import numpy as np
from numpy.typing import NDArray

Audio = NDArray[np.float32]

_ZEROS: Final = 16  # zero crossings of the sinc on each side: about 80 dB of stop band
_CUTOFF: Final = 0.92  # of the lower Nyquist frequency
_BLOCK_RATES: Final = (100, 50, 25)  # blocks per second tried until both sizes are whole


def block_rate(*rates: int) -> int:
    """Blocks per second (100, 50 or 25) that hold a whole number of samples at every rate."""
    for blocks in _BLOCK_RATES:
        if all(rate % blocks == 0 for rate in rates):
            return blocks
    raise ValueError(f"no common block for the sample rates {rates}")


def _kernel(source: int, target: int, source_block: int, target_block: int) -> tuple[Audio, int]:
    """The matrix that turns `history + block` source samples into one target block."""
    low = min(source, target)
    half = int(np.ceil(_ZEROS * source / low))
    position = half + np.arange(target_block)[:, None] * (source / target)
    offset = np.arange(2 * half + source_block)[None] - position
    cutoff = _CUTOFF * low / source  # cycles per source sample, times two
    window = np.where(np.abs(offset) <= half, np.kaiser(4097, 8.0)[_window_index(offset, half)], 0.0)
    matrix = cutoff * np.sinc(cutoff * offset) * window
    matrix /= matrix.sum(axis=1, keepdims=True)
    return matrix.astype(np.float32), 2 * half


def _window_index(offset: NDArray[np.float64], half: int) -> NDArray[np.int64]:
    return np.clip(np.rint((offset / half + 1.0) * 2048), 0, 4096).astype(np.int64)


class BlockResampler:
    """Streaming conversion: `push` one source block, get one target block (delay below 1 ms)."""

    def __init__(self, source: int, target: int) -> None:
        self.rate = block_rate(source, target)
        self.source_block = source // self.rate
        self.target_block = target // self.rate
        self._same = source == target
        self._matrix, history = _kernel(source, target, self.source_block, self.target_block)
        self._history: Audio = np.zeros(history, np.float32)

    def push(self, block: Audio) -> Audio:
        if self._same:
            return block
        window = np.concatenate([self._history, block])
        self._history = window[len(window) - len(self._history) :]
        return np.asarray(self._matrix @ window, np.float32)


def resample(audio: Audio, source: int, target: int) -> Audio:
    """The whole of `audio` at another rate, time aligned with the original."""
    if source == target or len(audio) == 0:
        return audio.astype(np.float32)
    rate = block_rate(source, target)
    source_block, target_block = source // rate, target // rate
    matrix, history = _kernel(source, target, source_block, target_block)
    wanted = int(round(len(audio) * target / source))
    blocks = -(-wanted // target_block)
    lead = history // 2  # so that the output is aligned with the input
    padded = np.zeros(blocks * source_block + history, np.float32)
    padded[lead : lead + len(audio)] = audio[: len(padded) - lead]
    windows = np.lib.stride_tricks.sliding_window_view(padded, history + source_block)[::source_block]
    return np.asarray(windows @ matrix.T, dtype=np.float32).reshape(-1)[:wanted]
