"""Text to speech on the processor for Portuguese: Kitten TTS 2 Mini.

It reads sounds and not letters. That is why its Portuguese is the one of Brazil, and also why a language needs its
own reading (`portuguese`) before this voice can speak it.

The model works in two halves (`graph`). The first one gives the score of a sentence: how long, how high and how strong
each sound is going to be. There it is changed to the manner and the mood of who speaks, and it already tells a face
all it needs. The second half turns it into sound, a bit at a time, so that a long sentence begins as soon as a short
one.
"""

from __future__ import annotations

import json
import time
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import numpy as np
from numpy.typing import NDArray

from app.light.audio.resample import Audio, resample
from app.light.runtime import session
from app.light.speaking.graph import Graph
from app.light.speaking.lipsync import planned
from app.light.speaking.portuguese import sounds
from app.light.speaking.synthesizer import VOICE_RATE, Saying
from app.protocol.live import Mood, SpokenName

_RATE: Final = 24000
_FRAME: Final = 600  # samples: 25 ms. The score has two numbers for each one, and the length of each sound in them
_EDGE: Final = 0  # what a sentence starts and ends with
_END: Final = 10
_MOST: Final = 350  # sounds in one go: with more it starts to lose words
_REST_S: Final = 0.2  # between the parts of a very long piece
_HALF: Final = 128  # of the numbers of a style: how it sounds, and then how it moves

# Where the model is cut, by the names its values have in there.
_PITCH: Final = "/Gather_19_output_0"  # in Hz, and about 0 where there is no voice
_STRENGTH: Final = "/Gather_20_output_0"  # a logarithm
_WORDS: Final = "/Gather_21_output_0"
_SCORE: Final = _PITCH, _STRENGTH, _WORDS, "durations"

_VOICED_HZ: Final = 40.0
_TURN: Final = 300 / _RATE  # how much of a wave there is in each number of the pitch, for each Hz
_ROUNDED: Final = 7  # numbers of the score over which a change comes and goes
_LATE: Final = 3.4  # frames: a sound is heard that much before the place the score gives it
_HEARD: Final = 11.0  # under the strongest sounds, in the units of the score: from there on it is silence
_LOUD: Final = 0.95, 0.21  # how loud the strongest sounds look, and how much each unit under them takes away

# The sound of a bit. The frames around it are made as well and not kept: each sound depends on its neighbours.
_AROUND: Final = 8  # frames on each side
_SILENCE: Final = 3  # and before the first word and after the last one
_JOIN: Final = VOICE_RATE // 150  # samples from one bit into the next
_FADE: Final = VOICE_RATE // 150
_LEAST: Final = 26  # frames of a bit
_LONGEST: Final = 130
_SAFELY: Final = 1.35  # times the work it is expected to be

# The model leaves a hiss over every vowel, which hurts in headphones. A voice repeats itself at each of its turns, and
# the hiss does not. And above its first harmonics a vowel has almost nothing of its own.
_NEIGHBOURS: Final = 0.35  # how much of each turn is taken from the ones before and after it
_HIGH_HZ: Final = 4300
_HISS_DB: Final = 5.0  # taken from there on
_IN_VOWELS: Final = -21.0  # dB from what is under it to what is above it
_IN_CONSONANTS: Final = -13.0

_VOWELS: Final = frozenset("aeiouæɐɛɔʊɪyAIOWYə")
_HISSING: Final = frozenset("fszʃʒʧʤx")
_MARKS: Final = frozenset(".,!?;:")


@dataclass(frozen=True)
class Manner:
    """How somebody speaks. As it is written here, it is how the model does it by itself."""

    pace: float = 1.0
    height: float = 1.0  # of the pitch, with the same throat
    melody: float = 1.0  # how far it goes up and down
    quiet: float = 0.0  # how much softer it is said, in the units of the model
    hush: float = 0.0  # and the hissing sounds, on top of it
    linger: float = 1.0  # on the stressed vowels
    last: float = 1.0  # and on the last vowel before a pause
    lift: float = 1.0  # of the word that asks or exclaims
    mellow: float = 0.0  # how close to the ear: a little more body, and less of what makes a voice hard

    def feeling(self, mood: Mood) -> Manner:
        change = _FEELINGS[mood]
        return Manner(
            pace=self.pace * change.pace,
            height=self.height * change.height,
            melody=self.melody * change.melody,
            quiet=self.quiet + change.quiet,
            hush=self.hush + change.hush,
            linger=self.linger * change.linger,
            last=self.last * change.last,
            lift=self.lift * change.lift,
            mellow=self.mellow + change.mellow,
        )


# What each mood changes in the manner of anybody.
_FEELINGS: Final[Mapping[Mood, Manner]] = {
    "": Manner(),
    "happy": Manner(pace=1.03, height=1.05, melody=1.15, quiet=-0.4, lift=1.06),
    "curious": Manner(height=1.03, melody=1.1, lift=1.08),
    "surprised": Manner(pace=1.02, height=1.08, melody=1.25, quiet=-0.4, linger=1.1, lift=1.1),
    "sorry": Manner(pace=0.93, height=0.96, melody=0.85, quiet=0.8, last=1.15),
    "proud": Manner(pace=0.97, melody=1.1, quiet=-0.3, linger=1.08),
    "calm": Manner(pace=0.94, height=0.98, melody=0.92, quiet=0.5, last=1.1),
}


@dataclass(frozen=True)
class Person:
    """A voice made of the ones in the pack: with how much of each it sounds, and with how much it moves."""

    pitch: float  # in Hz
    sound: Mapping[str, float]
    moves: Mapping[str, float]  # the melody and the pace
    manner: Manner


# One voice from Brazil, as she is: mixed with voices that are not from there, she sounded thin and foreign.
_BEATRIZ: Final = {"beatriz": 1.0}

# Every one of them speaks close to you, sure of herself, and none of them higher.
PEOPLE: Final = (
    Person(205, _BEATRIZ, _BEATRIZ, Manner(0.97, quiet=0.4, hush=1.0, last=1.10, mellow=0.6)),  # the usual one
    Person(  # calm
        205,
        _BEATRIZ,
        _BEATRIZ,
        Manner(0.92, 0.98, melody=0.95, quiet=0.5, hush=1.0, last=1.12, mellow=0.7),
    ),
    Person(  # lively
        205,
        _BEATRIZ,
        _BEATRIZ,
        Manner(1.03, melody=1.10, quiet=0.2, hush=1.0, last=1.06, lift=1.05, mellow=0.55),
    ),
)


@dataclass(frozen=True)
class Score:
    """For each sound of a sentence, what the model is asked for."""

    speed: Audio
    height: Audio
    melody: Audio
    strength: Audio


def score(read: Sequence[str], manner: Manner, pitch: float) -> Score:
    """`read`: the sounds, with the edges of the sentence, which are not any."""
    count = len(read)
    speed = np.full(count, manner.pace, np.float32)
    height = np.full(count, manner.height, np.float32)
    strength = np.full(count, -manner.quiet, np.float32)
    stressed = False
    tonic = vowel = None
    for at, sound in enumerate(read):
        if sound == "ˈ":
            stressed = True
        elif sound in _VOWELS:
            if stressed:
                speed[at] /= manner.linger
                tonic = at
            stressed, vowel = False, at
        elif sound in _HISSING:
            strength[at] -= manner.hush
        elif sound in _MARKS and vowel is not None:
            speed[vowel] /= manner.last
            if sound in "?!" and tonic is not None:
                height[tonic] *= manner.lift
                speed[tonic] /= manner.lift
            vowel = None
    # wider around the pitch of the person, not around zero
    height *= pitch ** (1 - manner.melody)
    return Score(speed, height, np.full(count, manner.melody, np.float32), strength)


@dataclass(frozen=True)
class _Plan:
    """A sentence that is not sound yet. Its voice goes from the frame `begins` to the frame `ends`."""

    signs: list[str]
    starts: NDArray[np.float64]  # the frame where each one begins to be heard
    style: Audio
    pitch: Audio
    strength: Audio
    words: Audio
    begins: int
    ends: int


class KittenVoice:
    def __init__(self, folder: Path, threads: int) -> None:
        self.tune(0, 1.0, 1.0)
        model = Graph((folder / "kitten_tts_2_mini.onnx").read_bytes())
        # The first half is mostly weights to unpack, and everybody waits for it before the first word.
        score = model.part({"input_ids": None, "style": None, "speed": ("sounds",)}, _SCORE)
        self._to_score = session(score, threads, unpacked=True, frugal=True)
        halfway: dict[str, tuple[int | str, ...] | None] = {name: (1, "halves") for name in (_PITCH, _STRENGTH)}
        sound = model.part({"style": None, **halfway, _WORDS: (1, 512, "frames")}, ["waveform"])
        self._to_sound = session(sound, threads, frugal=True)
        self._work = 0.008  # seconds that a frame of sound takes, learned from the last ones
        self._symbols: dict[str, int] = json.loads((folder / "vocab.json").read_text(encoding="utf-8"))
        voices: dict[str, Audio] = {}
        for file in ("voices_pt.npz", "voices_ja.npz"):
            with np.load(folder / file) as some:
                voices |= some
        self._styles = [_style(voices, person) for person in PEOPLE]

    def tune(self, voice: int, speed: float, size: float, names: tuple[SpokenName, ...] = ()) -> None:
        self._voice, self._speed, self._size, self._names = voice, speed, size, names

    def speak(self, text: str, language: str, mood: Mood = "", ahead: float = 0.0) -> Saying:
        manner = PEOPLE[self._voice].manner.feeling(mood)
        plans = [self._plan(part, manner) for part in _parts(sounds(text, self._names))]
        return self._saying(plans, text, self._bits(plans, manner.mellow, ahead)) if plans else Saying()

    # --- the score ---------------------------------------------------------------------------------

    @property
    def _played_as(self) -> int:
        """A smaller throat is the same sound played faster, so it is asked slower first."""
        return round(_RATE * self._size / 100) * 100

    def _seconds(self, frames: float) -> float:
        return frames * _FRAME / self._played_as

    def _plan(self, part: str, manner: Manner) -> _Plan:
        signs = ["", *(symbol for symbol in part if symbol in self._symbols), "", ""]
        tokens = [self._symbols.get(sign, _EDGE) for sign in signs]
        tokens[-2] = _END
        styles = self._styles[self._voice]  # as it sounds in a sentence of each length
        style = styles[[min(len(tokens) - 1, len(styles) - 1)]]
        asked = score(signs, manner, PEOPLE[self._voice].pitch)
        speed = asked.speed * np.float32(self._speed / self._size)
        given = {"input_ids": np.array([tokens], np.int64), "style": style, "speed": speed}
        pitch, strength, words, lengths = self._to_score.run(list(_SCORE), given)
        lengths = np.asarray(lengths).reshape(-1)
        height, melody = _spread(asked.height, lengths), _spread(asked.melody, lengths)
        pitch = np.where(pitch > _VOICED_HZ, height * np.maximum(pitch, _VOICED_HZ) ** melody, pitch)
        strength = strength + _spread(asked.strength, lengths)
        heard = np.flatnonzero(strength[0] > np.percentile(strength, 95) - _HEARD) // 2
        begins, ends = int(heard[0]), int(heard[-1]) + 1
        first, last = max(0, begins - _SILENCE), min(words.shape[2], ends + _SILENCE)
        starts = np.clip(np.cumsum(lengths) - lengths - _LATE, begins, ends)
        starts[1] = begins  # what is heard before the place of the first sound is already the first sound
        return _Plan(
            signs=signs,
            starts=starts - first,
            style=style,
            pitch=np.asarray(pitch[:, 2 * first : 2 * last], np.float32),
            strength=np.asarray(strength[:, 2 * first : 2 * last], np.float32),
            words=np.asarray(words[:, :, first:last], np.float32),
            begins=begins - first,
            ends=ends - first,
        )

    def _saying(self, plans: Sequence[_Plan], text: str, sound: Iterator[Audio]) -> Saying:
        """With what a face needs of it, which does not have to wait for the sound."""
        signs: list[str] = []
        starts: list[float] = []
        loudness: list[Audio] = []
        at = 0
        for plan in plans:
            if signs:
                loudness.append(np.zeros(round(_REST_S * 100), np.float32))
                at += len(loudness[-1])
            strongest = np.percentile(plan.strength, 95)
            times = np.arange(0, self._seconds(plan.ends - plan.begins), 0.01) / self._seconds(0.5)
            strength = plan.strength[0, 2 * plan.begins + times.astype(np.int64)]
            loudness.append(np.clip(_LOUD[0] + _LOUD[1] * (strength - strongest), 0, 1))
            signs += plan.signs
            starts += [at / 100 + self._seconds(start - plan.begins) for start in plan.starts]
            at += len(times)
        speech = planned(signs, starts, np.concatenate(loudness), text)
        return Saying(speech, at / 100, sound)

    # --- the sound ---------------------------------------------------------------------------------

    def _bits(self, plans: Sequence[_Plan], mellow: float, ahead: float) -> Iterator[Audio]:
        """`ahead`: seconds of voice that are still to be heard before this."""
        silent_at = time.perf_counter() + ahead
        for number, plan in enumerate(plans):
            if number:
                yield np.zeros(int(_REST_S * VOICE_RATE), np.float32)
            start = plan.begins
            before: Audio | None = None  # how the last bit went on
            while start < plan.ends:
                end = self._until(plan, start, silent_at - time.perf_counter())
                bit = self._sound(plan, start, end, mellow)
                into = np.linspace(0, 1, _JOIN, dtype=np.float32)
                if before is None:
                    bit[:_FADE] *= np.linspace(0, 1, _FADE, dtype=np.float32)
                else:
                    bit[:_JOIN] = before * (1 - into) + bit[:_JOIN] * into
                if end < plan.ends:
                    bit, before = bit[:-_JOIN], bit[-_JOIN:]
                else:
                    bit[-_FADE:] *= np.linspace(1, 0, _FADE, dtype=np.float32)
                silent_at = max(silent_at, time.perf_counter()) + len(bit) / VOICE_RATE
                yield bit
                start = end

    def _until(self, plan: _Plan, start: int, ahead: float) -> int:
        """Where this bit ends: at a weak moment, and with the next one ready before it was heard."""
        work = max(0.01, _SAFELY * self._work / self._seconds(1))
        if work > 0.8:  # on a slow processor only the whole of it is safe
            return plan.ends
        fits = ahead / self._seconds(1) / work - 2 * _AROUND
        lasts = 2 * _AROUND * work / (1 - work)  # from there on, each bit gives time for a longer one
        most = int(min(max(fits, lasts, _LEAST), _LONGEST))
        if start + 1.4 * most >= plan.ends:
            return plan.ends
        least = int(0.7 * most)
        weakest = plan.strength[0, 2 * (start + least) : 2 * (start + most)].argmin()
        return start + least + int(weakest) // 2

    def _sound(self, plan: _Plan, start: int, end: int, mellow: float) -> Audio:
        """Some frames of a plan, and `_JOIN` more samples when it goes on after them."""
        first, last = max(0, start - _AROUND), min(plan.words.shape[2], end + _AROUND)
        given = {
            "style": plan.style,
            _PITCH: _in_step(plan.pitch, 2 * first)[:, : 2 * (last - first)],
            _STRENGTH: plan.strength[:, 2 * first : 2 * last],
            _WORDS: plan.words[:, :, first:last],
        }
        began = time.perf_counter()
        made = np.asarray(self._to_sound.run(None, given)[0], np.float32).reshape(-1)
        took = (time.perf_counter() - began) / (last - first)
        self._work += 0.3 * (min(took, 2 * self._work) - self._work)  # something else may have kept the processor
        made = _cleaned(made, plan.pitch[0, 2 * first : 2 * last])
        audio = resample(made, self._played_as, VOICE_RATE)
        audio = _mellowed(audio, mellow) if mellow else audio
        each = VOICE_RATE * self._seconds(1)
        more = _JOIN if end < plan.ends else 0
        return audio[round((start - first) * each) : round((end - first) * each) + more]


def _spread(asked: Audio, lengths: NDArray[np.int64]) -> Audio:
    """From one for each sound to two for each frame, rounded so that nothing jumps."""
    edge = _ROUNDED // 2
    each = np.pad(np.repeat(asked, 2 * lengths), edge, mode="edge")
    return np.asarray(np.convolve(each, np.full(_ROUNDED, 1 / _ROUNDED), "valid"), np.float32)


def _in_step(pitch: Audio, first: int) -> Audio:
    """The pitch from there on. The model makes a wave that turns with it from zero, and two bits only meet as one if
    their waves do: this one makes up for the turns before it, in the frames that are not kept."""
    turns = float(pitch[0, :first].sum(dtype=np.float64)) * _TURN
    rest = pitch[:, first:].copy()
    rest[0, :_AROUND] += (turns - round(turns)) / _TURN / _AROUND
    return rest


def _style(voices: Mapping[str, Audio], person: Person) -> Audio:
    halves = (person.sound, slice(None, _HALF)), (person.moves, slice(_HALF, None))
    mixed = [sum(share * voices[name][:, half] for name, share in shares.items()) for shares, half in halves]
    return np.concatenate(mixed, axis=1, dtype=np.float32)


def _cleaned(sound: Audio, pitch: Audio) -> Audio:
    """Without the hiss that the model leaves over a voice."""
    voiced = pitch > _VOICED_HZ
    if not voiced.any():
        return sound
    at = np.arange(len(sound))
    middles = (np.arange(len(pitch)) + 0.5) * len(sound) / len(pitch)
    turn = _RATE / np.interp(at, middles[voiced], pitch[voiced])
    share = _NEIGHBOURS / 2 * np.interp(at, middles, _rolling(voiced.astype(np.float32), 3))
    around = np.interp(at - turn, at, sound) + np.interp(at + turn, at, sound)
    voice = np.asarray((1 - 2 * share) * sound + share * around, np.float32)

    low = np.asarray(np.convolve(voice, _UNDER, "same"), np.float32)
    high = np.asarray(voice - low, np.float32)
    above = 10 * np.log10((_rolling(high**2, _RATE // 100) + 1e-12) / (_rolling(low**2, _RATE // 100) + 1e-12))
    vowel = np.asarray(np.clip((_IN_CONSONANTS - above) / (_IN_CONSONANTS - _IN_VOWELS), 0, 1), np.float32)
    less = np.asarray(10 ** (-_HISS_DB / 20 * _rolling(vowel, _RATE // 130)), np.float32)
    return np.asarray(low + high * less, np.float32)


def _rolling(values: Audio, count: int) -> Audio:
    """The mean of the ones around each."""
    half = count // 2
    each = np.full(2 * half + 1, 1 / (2 * half + 1))
    return np.asarray(np.convolve(np.pad(values, half, mode="edge"), each, "valid"), np.float32)


def _under(hertz: float) -> Audio:
    """A filter that lets through only what is under it."""
    around = np.arange(-64, 65)
    filtered = np.sinc(2 * hertz / _RATE * around) * np.hamming(len(around))
    return np.asarray(filtered / filtered.sum(), np.float32)


_UNDER: Final = _under(_HIGH_HZ)


def _mellowed(audio: Audio, amount: float) -> Audio:
    """What makes a voice hard is between 2 and 5 kHz. The air above it stays."""
    size = 1 << (len(audio) + VOICE_RATE // 20).bit_length()
    octaves = np.log2(np.maximum(np.fft.rfftfreq(size, 1 / VOICE_RATE), 1.0))

    def around(hertz: float, width: float) -> Audio:
        return np.asarray(np.exp(-(((octaves - np.log2(hertz)) / width) ** 2)), np.float32)

    decibels = 2.0 * around(260, 0.9) - 6.0 * around(3100, 0.95) - 2.0 * around(7000, 0.5)
    softer = np.fft.rfft(audio, size) * 10 ** (amount * decibels / 20)
    return np.fft.irfft(softer, size)[: len(audio)].astype(np.float32)


def _parts(said: str) -> list[str]:
    """Cut where there is a mark, or at least between two words."""
    parts = []
    while len(said) > _MOST:
        room = said[:_MOST]
        cut = max(room.rfind(mark) for mark in ".!?;:,") + 1 or room.rfind(" ") + 1 or _MOST
        parts.append(said[:cut].strip())
        said = said[cut:].strip()
    return [part for part in (*parts, said) if part]
