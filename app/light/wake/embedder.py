"""Speech embeddings every 80 ms: what a sound is like, not who says it.

Google's `speech_embedding` network, fed by the mel spectrogram openWakeWord published for it.
The values are centred with the average of real speech in four languages (background.npz), so
that two different words are far apart.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

import numpy as np
from numpy.typing import NDArray

from app.light.audio.resample import Audio
from app.light.runtime import session

Embeddings = NDArray[np.float32]  # (frames, 96), each of length 1

HOP: Final = 1280  # samples: 80 ms
_MEL_CONTEXT: Final = 480  # samples the spectrogram needs before a block
_WINDOW: Final = 76  # mel frames the network looks at: 0.76 s
_MEL_STEP: Final = 8  # mel frames in HOP


class Embedder:
    def __init__(self, folder: Path) -> None:
        self._mel = session(folder / "melspectrogram.onnx")
        self._network = session(folder / "embedding_model.onnx")
        with np.load(Path(__file__).with_name("background.npz")) as saved:
            self._mean, self._spread = saved["mu"], saved["sd"]
        self.reset()

    def reset(self) -> None:
        """Forget what was heard: as after a second and a half of silence."""
        self._sound: Audio = np.zeros(_MEL_CONTEXT, np.float32)
        quiet = self._spectrogram(np.zeros(_WINDOW * 160 + _MEL_CONTEXT, np.float32))
        self._frames = quiet[-(_WINDOW - _MEL_STEP) :]

    def push(self, block: Audio) -> Embeddings:
        """The embeddings completed by this block: none or a few."""
        self._sound = np.concatenate([self._sound, block])
        ready: list[Embeddings] = []
        while len(self._sound) >= HOP + _MEL_CONTEXT:
            fresh = self._spectrogram(self._sound[: HOP + _MEL_CONTEXT])[-_MEL_STEP:]
            self._sound = self._sound[HOP:]
            window = np.concatenate([self._frames, fresh])
            self._frames = window[_MEL_STEP:]
            ready.append(self._embed(window[None]))
        return np.concatenate(ready) if ready else np.zeros((0, 96), np.float32)

    def phrase(self, audio: Audio) -> Embeddings:
        """The embeddings that end inside this recording, as if silence came before it."""
        self.reset()
        found = self.push(np.concatenate([audio, np.zeros(-len(audio) % HOP, np.float32)]))
        self.reset()
        return found

    def _spectrogram(self, sound: Audio) -> NDArray[np.float32]:
        out = self._mel.run(None, {"input": (sound * 32767).astype(np.float32)[None]})[0]
        return np.asarray(np.asarray(out).reshape(-1, 32) / 10 + 2, np.float32)

    def _embed(self, windows: NDArray[np.float32]) -> Embeddings:
        out = self._network.run(None, {"input_1": windows[..., None].astype(np.float32)})[0]
        centred = (np.asarray(out, np.float32).reshape(-1, 96) - self._mean) / self._spread
        return np.asarray(centred / (np.linalg.norm(centred, axis=1, keepdims=True) + 1e-9), np.float32)
