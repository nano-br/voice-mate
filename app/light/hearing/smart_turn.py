"""Did the person finish, or only stop to think? Smart Turn v3 answers from the tone of voice.

The model wants Whisper's log-mel picture of the last 8 seconds. It is computed here with numpy, so
the engine does not need the transformers package the reference implementation uses.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

import numpy as np

from app.light.audio.resample import Audio
from app.light.runtime import session

_RATE: Final = 16000
_SPAN: Final = 8 * _RATE
_FFT: Final = 400
_HOP: Final = 160
_BANDS: Final = 80


def _mel_filters() -> Audio:
    """Slaney style filter bank, the one Whisper was trained with."""
    linear = 200 / 3
    knee = 1000 / linear
    step = np.log(6.4) / 27

    def to_mel(hertz: float) -> float:
        return float(knee + np.log(hertz / 1000) / step) if hertz >= 1000 else hertz / linear

    mels = np.linspace(to_mel(0.0), to_mel(_RATE / 2), _BANDS + 2)
    edges = np.where(mels >= knee, 1000 * np.exp(step * (mels - knee)), mels * linear)
    bins = np.linspace(0, _RATE / 2, _FFT // 2 + 1)
    width = np.diff(edges)
    ramps = edges[:, None] - bins[None]
    triangles = np.maximum(0.0, np.minimum(-ramps[:-2] / width[:-1, None], ramps[2:] / width[1:, None]))
    return np.asarray(triangles * (2 / (edges[2:] - edges[:-2]))[:, None], np.float32)


_FILTERS: Final = _mel_filters()
_WINDOW: Final = np.hanning(_FFT + 1)[:-1].astype(np.float32)
_FRAMES: Final = np.arange(_FFT)[None] + _HOP * np.arange(1 + _SPAN // _HOP)[:, None]


def log_mel(audio: Audio) -> Audio:
    """The last 8 seconds, aligned to the right, as the model expects them."""
    clip = audio[-_SPAN:]
    if len(clip) < _SPAN:
        clip = np.concatenate([np.zeros(_SPAN - len(clip), np.float32), clip])
    clip = (clip - clip.mean()) / np.sqrt(clip.var() + 1e-7)
    padded = np.pad(clip, _FFT // 2, mode="reflect")
    power = np.abs(np.fft.rfft(padded[_FRAMES] * _WINDOW, axis=1)) ** 2
    mel = np.log10(np.maximum(_FILTERS @ power.T[:, :-1], 1e-10))
    return np.asarray((np.maximum(mel, mel.max() - 8) + 4) / 4, np.float32)


class SmartTurn:
    def __init__(self, model: Path, threads: int = 2) -> None:
        self._session = session(model, threads)

    def finished(self, audio: Audio) -> float:
        """Probability that the turn in this clip is complete."""
        out = self._session.run(None, {"input_features": log_mel(audio)[None]})
        return float(np.asarray(out[0]).reshape(-1)[0])
