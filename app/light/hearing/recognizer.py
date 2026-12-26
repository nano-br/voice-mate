"""Speech to text on the processor, through sherpa-onnx. One class, one entry per model pack."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final, Protocol

import numpy as np

from app.light.audio.resample import Audio

if TYPE_CHECKING:
    import sherpa_onnx

log = logging.getLogger(__name__)

_RATE: Final = 16000
_TAIL: Final = np.zeros(int(0.15 * _RATE), np.float32)  # the last word needs a little silence after it
_LAST_WORD_S: Final = 0.35  # the models tell where a token starts, not where it ends


@dataclass(frozen=True)
class Word:
    text: str
    start: float  # seconds from the beginning of the clip
    end: float


@dataclass(frozen=True)
class Transcript:
    text: str = ""
    words: tuple[Word, ...] = ()


class Recognizer(Protocol):
    def transcribe(self, audio: Audio) -> Transcript: ...


def _is_han(char: str) -> bool:
    return "\u4e00" <= char <= "\u9fff"


def words_of(tokens: list[str], starts: list[float], length: float) -> tuple[Word, ...]:
    """Joins word pieces. A space (or its marker) begins a word, on its own or at the start of a
    piece; Chinese has no spaces, so each character is a word."""
    pieces: list[tuple[str, float]] = []
    spaced = False
    for token, start in zip(tokens, starts, strict=False):
        text = token.replace("\u2581", " ")
        if not text.strip():
            spaced = True
            continue
        fresh = spaced or text[0] == " " or not pieces or _is_han(text[0]) or _is_han(pieces[-1][0][-1])
        spaced = False
        if fresh and any(char.isalnum() for char in text):
            pieces.append((text.strip(), start))
        elif pieces:
            pieces[-1] = (pieces[-1][0] + text.strip(), pieces[-1][1])
        else:
            pieces.append((text.strip(), start))
    ends = [start for _, start in pieces[1:]] + [min(length, pieces[-1][1] + _LAST_WORD_S)] if pieces else []
    return tuple(Word(text, start, max(start, end)) for (text, start), end in zip(pieces, ends, strict=True))


class SherpaRecognizer:
    """Decodes a whole clip at once: fast enough here to decode again as the person speaks."""

    def __init__(self, recognizer: sherpa_onnx.OfflineRecognizer) -> None:
        self._recognizer = recognizer

    def transcribe(self, audio: Audio) -> Transcript:
        stream = self._recognizer.create_stream()
        stream.accept_waveform(_RATE, np.concatenate([audio, _TAIL]))
        self._recognizer.decode_stream(stream)
        result = stream.result
        words = words_of(list(result.tokens), list(result.timestamps), len(audio) / _RATE)
        return Transcript(result.text.strip(), words)


def load(folder: Path, threads: int) -> SherpaRecognizer:
    """The recogniser of an installed pack, told apart by its files."""
    import sherpa_onnx

    tokens = str(folder / "tokens.txt")
    if (folder / "encoder.int8.onnx").exists():
        model = sherpa_onnx.OfflineRecognizer.from_transducer(
            tokens=tokens,
            encoder=str(folder / "encoder.int8.onnx"),
            decoder=str(folder / "decoder.int8.onnx"),
            joiner=str(folder / "joiner.int8.onnx"),
            num_threads=threads,
            model_type="nemo_transducer",
            provider="cpu",
        )
    else:
        model = sherpa_onnx.OfflineRecognizer.from_sense_voice(
            tokens=tokens,
            model=str(folder / "model.int8.onnx"),
            num_threads=threads,
            use_itn=True,
            provider="cpu",
        )
    return SherpaRecognizer(model)
