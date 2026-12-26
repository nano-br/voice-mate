"""From the sound of a sentence to the shapes of a mouth, and to when each word is said.

A very small network (lips.npz, 43 KB) tells twelve kinds of sound apart, every 10 ms. The mouth
is the mix of their shapes; the word times come from lining those sounds up with the letters. It
works from the audio, so it follows any voice, and costs about a hundredth of real time. A voice that
knows beforehand which sounds it is going to say, and when, has nothing to be guessed (`planned`).
"""

from __future__ import annotations

import base64
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

import numpy as np
from numpy.typing import NDArray

from app.light.audio.resample import Audio, resample
from app.protocol.live import MOUTH_CHANNELS, MOUTH_RATE, WordTime

Matrix = NDArray[np.float32]

_RATE: Final = 16000
_HOP: Final = 160  # 100 frames per second in here, MOUTH_RATE on the way out
_WINDOW: Final = 400
_FFT: Final = 512
_CONTEXT: Final = 4  # frames on each side, two apart
_GLIDE: Final = 1.0  # frames: from one planned sound to the next
# A mouth is on its way to the next sound before it is quite there. As wide as the mouths taken from the audio.
_REACH: Final = np.array([0.8, 0.77, 0.7, 0.88, 1.0, 1.0], np.float32)

_SILENCE, _P = 0, 6
# How each sound looks:        open  wide  round tongue teeth press
_SHAPES: Final = np.array(
    [
        [0.00, 0.00, 0.00, 0.00, 0.00, 0.00],  # silence
        [0.95, 0.10, 0.00, 0.45, 0.25, 0.00],  # 1 a
        [0.58, 0.42, 0.00, 0.50, 0.45, 0.00],  # 2 e
        [0.30, 0.72, 0.00, 0.30, 0.75, 0.00],  # 3 i
        [0.62, 0.00, 0.80, 0.20, 0.00, 0.00],  # 4 o
        [0.30, 0.00, 1.00, 0.00, 0.00, 0.00],  # 5 u
        [0.00, 0.00, 0.05, 0.00, 0.00, 1.00],  # 6 p b m
        [0.12, 0.10, 0.00, 0.00, 1.00, 0.20],  # 7 f v
        [0.17, 0.42, 0.00, 0.00, 1.00, 0.00],  # 8 s z
        [0.27, 0.00, 0.55, 0.00, 0.80, 0.00],  # 9 sh
        [0.32, 0.15, 0.00, 0.90, 0.30, 0.00],  # 10 t d n l r
        [0.38, 0.08, 0.00, 0.20, 0.20, 0.00],  # 11 k g
    ],
    np.float32,
)
# Letters (accents removed) of each sound, in the order of the table above.
_LETTERS: Final = (
    "",
    "aàáя",
    "eэе",
    "iyиыйі",
    "oоё",
    "uwую",
    "pbmпбм",
    "fvфв",
    "szcсзц",
    "xjшщчж",
    "tdnlrтднлр",
    "kgqкгхх",
)
_PAIRS: Final = {
    "nh": 10,
    "lh": 10,
    "ll": 10,
    "th": 8,
    "ch": 9,
    "sh": 9,
    "rr": 11,
    "qu": 11,
    "gu": 11,
    "ck": 11,
    "ss": 8,
    "ph": 7,
}
_LETTER: Final = {letter: sound for sound, letters in enumerate(_LETTERS) for letter in letters}
# And the signs of a voice that reads sounds.
_SIGNS: Final = (".,!?;:", "aæɐə", "eɛ", "iɪy", "oɔ", "uʊw", "pbm", "fv", "sz", "ʃʒʧʤ", "tdnlrɾɲ", "kɡŋxh")
_SIGN: Final = {"": _SILENCE, **{sign: sound for sound, signs in enumerate(_SIGNS) for sign in signs}}
_GLIDES: Final = {"A": "ei", "I": "ai", "O": "ou", "W": "au", "Y": "oi"}  # one sign for two sounds
_STRESSES: Final = "ˈˌ"
_TOKEN = re.compile(r"\S+")
_HAN = re.compile(r"[\u4e00-\u9fff]")


@dataclass(frozen=True)
class Speech:
    """What a face and captions need to follow a piece of audio."""

    mouth: NDArray[np.uint8] = field(default_factory=lambda: np.zeros((0, MOUTH_CHANNELS), np.uint8))  # at MOUTH_RATE
    words: tuple[WordTime, ...] = ()

    def encoded(self) -> str:
        return base64.b64encode(self.mouth.tobytes()).decode("ascii")


class LipSync:
    def __init__(self, weights: Path = Path(__file__).with_name("lips.npz")) -> None:
        with np.load(weights) as saved:
            self._mean, self._scale = saved["mu"], saved["sd"]
            self._layers = [(saved["W1"], saved["b1"]), (saved["W2"], saved["b2"])]
        self._bank = _filter_bank()
        self._hann = np.hanning(_WINDOW)

    def follow(self, audio: Audio, rate: int, text: str) -> Speech:
        if len(audio) < rate // 20:
            return Speech()
        kinds, loudness = self.kinds(audio, rate)
        seconds = len(audio) / rate
        return Speech(_mouth(kinds, loudness, seconds), _align(kinds, text, seconds))

    def kinds(self, audio: Audio, rate: int) -> tuple[Matrix, Matrix]:
        """A hundred times a second: how likely each kind of sound is, and how loud it is."""
        sound = resample(audio, rate, _RATE)
        features, loudness = self._features(sound * (0.7 / max(1e-6, float(np.abs(sound).max()))))
        return self._kinds(features), loudness

    def _features(self, sound: Audio) -> tuple[Matrix, Matrix]:
        padded = np.concatenate([np.zeros(_WINDOW // 2, np.float32), sound, np.zeros(_WINDOW, np.float32)])
        frames = np.lib.stride_tricks.sliding_window_view(padded, _WINDOW)[::_HOP] * self._hann
        spectrum = np.log(np.abs(np.fft.rfft(frames, _FFT)) ** 2 @ self._bank.T + 1e-7)
        energy = np.log((frames * frames).mean(axis=1) + 1e-8)
        top = np.percentile(energy, 95)
        crossings = (np.abs(np.diff(np.sign(np.diff(frames, axis=1)), axis=1)) > 0).mean(axis=1)
        columns = [
            (spectrum - spectrum.mean(axis=1, keepdims=True)) / 2.0,
            ((energy - top) / 3.0)[:, None],
            (crossings * 4 - 1)[:, None],
        ]
        loudness = np.clip((energy - top + 4.6) / 4.4, 0, 1)
        return np.concatenate(columns, axis=1).astype(np.float32), loudness.astype(np.float32)

    def _kinds(self, features: Matrix) -> Matrix:
        """Probability of each kind of sound in each frame."""
        edge = 2 * _CONTEXT
        padded = np.pad(features, ((edge, edge), (0, 0)), mode="edge")
        seen = np.concatenate([padded[2 * i : 2 * i + len(features)] for i in range(2 * _CONTEXT + 1)], axis=1)
        (first, first_bias), (second, second_bias) = self._layers
        score = np.tanh((seen - self._mean) / self._scale @ first + first_bias) @ second + second_bias
        score = np.exp(score - score.max(axis=1, keepdims=True))
        return np.asarray(score / score.sum(axis=1, keepdims=True), np.float32)


def planned(signs: Sequence[str], starts: Sequence[float], loudness: Matrix, text: str) -> Speech:
    """The speech of a voice that is going to say `signs`, each one from its second in `starts` on. A sign may be a
    sound, a mark, a stress or the space between two words, and "" is silence. `loudness`: a hundred times a second,
    from 0 to 1."""
    seconds = len(loudness) / 100
    said: list[str] = []
    begins: list[float] = []
    for sign, start, end in zip(signs, starts, [*starts[1:], seconds], strict=True):
        parts = _GLIDES.get(sign, (sign,))
        said += parts
        begins += [start + (end - start) * part / len(parts) for part in range(len(parts))]
    looks = [_SIGN.get(sign, -1) for sign in said]
    for at, sign in enumerate(said):  # what is no sound looks like the one before it
        if looks[at] < 0 and sign not in _STRESSES:
            looks[at] = looks[at - 1] if at else _SILENCE
    for at in reversed(range(len(said) - 1)):  # and a stress like the one after it
        looks[at] = looks[at + 1] if looks[at] < 0 else looks[at]
    apart = [_SILENCE if sign == " " else look for sign, look in zip(said, looks, strict=True)]
    now = np.searchsorted(begins, np.arange(len(loudness)) / 100, side="right") - 1
    every = np.eye(len(_SHAPES), dtype=np.float32)
    mouth = _mouth(_smooth(every[np.array(looks)[now]], _GLIDE), loudness, seconds)
    return Speech(np.rint(mouth * _REACH).astype(np.uint8), _align(every[np.array(apart)[now]], text, seconds))


def _filter_bank() -> NDArray[np.float64]:
    edges = np.geomspace(120, 7600, 22)
    bins = np.arange(_FFT // 2 + 1) * _RATE / _FFT
    low, middle, high = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    bank = np.clip(np.minimum((bins - low) / (middle - low), (high - bins) / (high - middle)), 0, None)
    return np.asarray(bank / bank.sum(axis=1, keepdims=True))


def _smooth(track: Matrix, frames: float) -> Matrix:
    reach = int(3 * frames) + 1
    kernel = np.exp(-0.5 * (np.arange(-reach, reach + 1) / frames) ** 2)
    kernel /= kernel.sum()
    padded = np.pad(track, ((reach, reach), (0, 0)), mode="edge")
    columns = [np.convolve(padded[:, column], kernel, "valid") for column in range(track.shape[1])]
    return np.stack(columns, axis=1).astype(np.float32)


def _mouth(kinds: Matrix, loudness: Matrix, seconds: float) -> NDArray[np.uint8]:
    voice = np.clip(loudness * 1.15, 0, 1)[:, None]
    sharp = kinds**1.25
    mouth = sharp / sharp.sum(axis=1, keepdims=True) @ _SHAPES
    mouth[:, 0] *= 0.35 + 0.65 * voice[:, 0]
    mouth[:, 3:5] *= voice
    mouth = _smooth(mouth, 2.0)
    closed = _smooth(kinds[:, _P : _P + 1], 1.2)[:, 0]  # lips that meet are what the eye checks first
    mouth[:, 0] *= 1.12 * (1 - np.clip(1.25 * closed, 0, 1))
    wanted = max(1, round(seconds * MOUTH_RATE))
    at = np.minimum(np.arange(wanted) * (100 // MOUTH_RATE), len(mouth) - 1)
    return np.rint(np.clip(mouth[at], 0, 1) * 255).astype(np.uint8)


def _sounds_of(word: str) -> list[int]:
    plain = "".join(c for c in unicodedata.normalize("NFD", word.lower()) if not unicodedata.combining(c))
    found: list[int] = []
    index = 0
    while index < len(plain):
        pair = _PAIRS.get(plain[index : index + 2])
        sound = pair or _LETTER.get(plain[index], 0)
        if sound:
            found.append(sound)
        index += 2 if pair else 1
    return found


def _pieces(text: str) -> list[tuple[int, int]]:
    """First and last character of each word; in Chinese, of each character."""
    found: list[tuple[int, int]] = []
    for match in _TOKEN.finditer(text):
        first, last = match.span()
        if _HAN.search(match.group()):
            found.extend((at, at + 1) for at in range(first, last) if text[at].isalnum())
        elif any(char.isalnum() for char in match.group()):
            found.append((first, last))
    return found


def walk(kinds: Matrix, sounds: list[int]) -> NDArray[np.int64]:
    """Which of the sounds, said in this order, each frame belongs to (Viterbi)."""
    score = np.log(kinds + 0.02)[:, sounds]
    frames, states = score.shape
    skippable = np.array(sounds) == _SILENCE
    best = np.full(states, -1e9)
    best[0], best[1] = score[0, 0], score[0, 1]
    steps = np.zeros((frames, states), np.int8)
    for frame in range(1, frames):
        following = np.concatenate([[-1e9], best[:-1]]) - 0.35
        jumping = np.concatenate([[-1e9, -1e9], best[:-2]]) - 0.5
        jumping[2:][~skippable[1:-1]] -= 2.5  # skipping a letter costs more than skipping a pause
        options = np.stack([best, following, jumping])
        steps[frame] = options.argmax(axis=0)
        best = options.max(axis=0) + score[frame]
    way = np.zeros(frames, np.int64)
    state = states - 1 if best[-1] > best[-2] else states - 2
    for frame in range(frames - 1, -1, -1):
        way[frame] = state
        state -= int(steps[frame, state])
    return way


def _align(kinds: Matrix, text: str, seconds: float) -> tuple[WordTime, ...]:
    """When each word is said: the letters and the frames walk together."""
    pieces = _pieces(text)
    if not pieces:
        return ()
    sounds, owner = [_SILENCE], [-1]
    for index, (first, last) in enumerate(pieces):
        spelled = _sounds_of(text[first:last]) or [1, 10]  # digits, symbols, Chinese: something is said
        sounds += [*spelled, _SILENCE]
        owner += [index] * len(spelled) + [-1]
    way = walk(kinds, sounds)
    starts, ends = np.full(len(pieces), -1.0), np.full(len(pieces), -1.0)
    for frame, state in enumerate(way):
        word = owner[state]
        if word >= 0:
            starts[word] = frame / 100 if starts[word] < 0 else starts[word]
            ends[word] = (frame + 1) / 100
    times: list[WordTime] = []
    before = 0.0
    for index, (first, last) in enumerate(pieces):
        start = float(starts[index]) if starts[index] >= 0 else before
        before = min(seconds, max(start, float(ends[index])))
        times.append(WordTime(round(min(start, seconds), 3), round(before, 3), first, last))
    return tuple(times)
