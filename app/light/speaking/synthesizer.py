"""Text to speech on the processor: Supertonic 3 through sherpa-onnx.

The model refines its answer in steps: more steps sound better and take longer. The first piece
of a reply gets as many as fit in the time a person does not notice; the next ones use the time
bought by what is already playing (`Pace`).
"""

from __future__ import annotations

import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Final, Protocol

import numpy as np

from app.light.audio.resample import Audio, resample
from app.light.speaking import accent
from app.light.speaking.lipsync import LipSync, Speech
from app.light.speaking.pronounce import for_the_voice
from app.protocol.live import Mood, SpokenName

if TYPE_CHECKING:
    import sherpa_onnx

VOICE_RATE: Final = 44100
FEWEST_STEPS: Final = 5  # under it the beginning of a reply sounded rough
MOST_STEPS: Final = 10
FIRST_PIECE_S: Final = 0.24  # worth spending on the first words of a reply
_MOMENT: Final = VOICE_RATE // 100
_HEARD: Final = 10 ** (-44 / 20)  # of the loudest moment: the "s" that begins a sentence is that soft at first
_FAINTEST: Final = 0.0005  # under it there is nothing to hear
_EDGE: Final = int(0.012 * VOICE_RATE)  # silence kept around the voice
_FADE: Final = int(0.006 * VOICE_RATE)
_TIMBRES: Final = (*[accent.HIGH] * 5, accent.MIDDLE, *[accent.DEEP] * 4)  # of its ten voices
_AS_IT_IS: Final = 1  # the usual voice is heard exactly as the model makes it
# This model has no other way of showing what it feels.
_PACES: Final[Mapping[Mood, float]] = {
    "": 1.0, "happy": 1.04, "curious": 1.0, "surprised": 1.03, "sorry": 0.93, "proud": 0.98, "calm": 0.95,
}  # fmt: skip
_LANGUAGES: Final = frozenset(
    "ar bg cs da de el en es et fi fr hi hr hu id it ja ko lt lv nl pl pt ro ru sk sl sv tr uk vi".split()
)


@dataclass(frozen=True)
class Saying:
    """A piece as soon as its first sound can be had."""

    speech: Speech = field(default_factory=Speech)  # of all of it
    seconds: float = 0.0  # that it lasts, more or less
    sound: Iterable[Audio] = ()  # one bit after the other, made as they are asked for


class Synthesizer(Protocol):
    def speak(self, text: str, language: str, mood: Mood = "", ahead: float = 0.0) -> Saying:
        """Mono at VOICE_RATE, without silence around it. `ahead`: seconds of voice still to be heard before this
        one, which is the time there is to make it."""

    def tune(self, voice: int, speed: float, size: float, names: tuple[SpokenName, ...] = ()) -> None:
        """From the next piece on."""


class Pace:
    """How many steps fit in the time there is, learned from what the last ones took."""

    def __init__(self) -> None:
        self._per_step = 0.0030  # seconds for one character and one step, on an average processor
        self._fixed = 0.05

    def steps(self, text: str, seconds: float) -> int:
        fitting = int((seconds - self._fixed) / (self._per_step * _length(text)))
        return min(MOST_STEPS, max(FEWEST_STEPS, fitting))

    def took(self, text: str, steps: int, seconds: float) -> None:
        measured = max(0.0, seconds - self._fixed) / (steps * _length(text))
        self._per_step += 0.35 * (measured - self._per_step)


def _length(text: str) -> int:
    return max(12, len(text))


class SupertonicVoice:
    def __init__(self, folder: Path, threads: int, lips: LipSync) -> None:
        import sherpa_onnx

        self.tune(0, 1.0, 1.0)
        self._lips = lips
        self._pace = Pace()
        self._new_config = sherpa_onnx.GenerationConfig
        self._tts = sherpa_onnx.OfflineTts(_config(folder, threads))

    def tune(self, voice: int, speed: float, size: float, names: tuple[SpokenName, ...] = ()) -> None:
        self._voice, self._speed, self._size, self._names = voice, speed, size, names

    def speak(self, text: str, language: str, mood: Mood = "", ahead: float = 0.0) -> Saying:
        began = time.perf_counter()
        steps = self._pace.steps(text, max(FIRST_PIECE_S, ahead * 0.6))
        audio = self._made(for_the_voice(text, language, self._names), language, mood, steps)
        self._pace.took(text, steps, time.perf_counter() - began)
        return Saying(self._lips.follow(audio, VOICE_RATE, text), len(audio) / VOICE_RATE, (audio,))

    def _made(self, text: str, language: str, mood: Mood, steps: int) -> Audio:
        config = self._new_config()
        config.sid = self._voice
        config.num_steps = steps
        # A smaller throat is the same sound played faster, so it is asked slower first.
        config.speed = self._speed * _PACES[mood] / self._size
        config.extra = {"lang": language if language in _LANGUAGES else "na"}
        made = self._tts.generate(text, config)
        audio = np.asarray(made.samples, np.float32)
        if language == "pt" and self._voice != _AS_IT_IS:
            audio = accent.mend(audio, made.sample_rate, text, self._lips, _TIMBRES[self._voice])
        played_as = round(made.sample_rate * self._size / 100) * 100
        return trim(resample(audio, played_as, VOICE_RATE))


def _config(folder: Path, threads: int) -> sherpa_onnx.OfflineTtsConfig:
    import sherpa_onnx

    supertonic = sherpa_onnx.OfflineTtsSupertonicModelConfig(
        duration_predictor=str(folder / "duration_predictor.int8.onnx"),
        text_encoder=str(folder / "text_encoder.int8.onnx"),
        vector_estimator=str(folder / "vector_estimator.int8.onnx"),
        vocoder=str(folder / "vocoder.int8.onnx"),
        tts_json=str(folder / "tts.json"),
        unicode_indexer=str(folder / "unicode_indexer.bin"),
        voice_style=str(folder / "voice.bin"),
    )
    model = sherpa_onnx.OfflineTtsModelConfig(supertonic=supertonic, num_threads=threads, provider="cpu")
    return sherpa_onnx.OfflineTtsConfig(model=model, max_num_sentences=1)


def trim(audio: Audio) -> Audio:
    """Cuts the silence at both ends and softens the cuts: pieces are joined with chosen pauses."""
    moments = audio[: len(audio) // _MOMENT * _MOMENT].reshape(-1, _MOMENT)
    loudness = np.sqrt((moments * moments).mean(axis=1))
    loud = np.flatnonzero(loudness > max(_FAINTEST, _HEARD * float(loudness.max(initial=0.0))))
    if len(loud) == 0:
        return audio[:0]
    cut = audio[max(0, int(loud[0]) * _MOMENT - _EDGE) : (int(loud[-1]) + 1) * _MOMENT + 4 * _EDGE].copy()
    ramp = np.linspace(0, 1, min(_FADE, len(cut) // 2), dtype=np.float32)
    cut[: len(ramp)] *= ramp
    cut[len(cut) - len(ramp) :] *= ramp[::-1]
    return cut
