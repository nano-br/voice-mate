"""The accent of Brazil, for a voice that learned one Portuguese for both sides of the ocean.

What gives the voice away is the s that closes a syllable: in "espera", "gosto" or "dois" it often
says "sh", as in Lisbon. The rest is right, and writing the text in other ways changes it only
sometimes, so the sound is mended: where the letters say there is an s and a "sh" was heard, its
noise is traded for the noise of an s, just as long and nearly as strong.
"""

from __future__ import annotations

import functools
from typing import Final, NamedTuple

import numpy as np
from numpy.typing import NDArray

from app.light.audio.resample import Audio
from app.light.speaking.lipsync import LipSync, Matrix, walk

_F, _S, _SH = 7, 8, 9  # kinds of sound of the network of the lips
# What each letter may sound like: the kinds of sound, and how much each one counts. A "t" begins
# with a silence, and an "e" may be an "i".
_SILENCE, _NOISE, _SHARP, _HUSH, _TONGUE, _STOP, _BACK, _LIPS, _NASAL, _TEETH, _A, _E, _O, _VOICED = range(14)
_HEARD: Final[tuple[dict[int, float], ...]] = (
    {0: 1.0},
    {8: 1.0, 9: 1.0},  # an s or a "sh", whichever was said
    {8: 1.0, 9: 0.3},
    {9: 1.0, 8: 0.3},
    {10: 1.0},
    {10: 1.0, 0: 0.7},
    {11: 1.0, 0: 0.7},
    {6: 1.0, 0: 0.7},
    {6: 1.0, 10: 0.3},
    {7: 1.0},
    {1: 1.0, 2: 0.3, 4: 0.3},
    {2: 1.0, 3: 1.0},
    {4: 1.0, 5: 1.0},
    {11: 1.0, 10: 0.5},
)
_PAIRS: Final = {
    "nh": _TONGUE,
    "lh": _TONGUE,
    "ch": _HUSH,
    "sh": _HUSH,
    "rr": _VOICED,
    "qu": _BACK,
    "gu": _BACK,
    "ss": _SHARP,
}
_SOUNDS: Final = {
    letter: sound
    for letters, sound in (
        ("aàáâã", _A),
        ("eéêiíy", _E),
        ("oóôõuúüw", _O),
        ("pb", _LIPS),
        ("m", _NASAL),
        ("fv", _TEETH),
        ("sçz", _SHARP),
        ("jx", _HUSH),
        ("td", _STOP),
        ("nlr", _TONGUE),
        ("kgqc", _BACK),
    )
    for letter in letters
}
_VOWELS: Final = frozenset("aàáâãeéêiíyoóôõuúü")
_FRONT: Final = frozenset("eéêií")

_FRAMES: Final = 100  # a second, in the kinds of sound
_SHORTEST: Final = 3  # frames of noise worth mending
_NEAR: Final = 8  # frames between a noise and the letter it may still be of
_ENOUGH: Final = 0.3  # share of "sh" from which it is heard as one
_FAINT: Final = 10**-4.6  # beside the loudest moment, noise that nobody hears
_STRENGTH: Final = 0.8  # an s is a little softer than a "sh"
_SPLIT_HZ: Final = 1500.0  # the voice is under it, the noise above
_REACH_S: Final = 0.02  # the noise begins and ends a little outside of the frames that are sure
_RAMP_S: Final = 0.006

_BANDS_HZ: Final = (2000, 3100, 3900, 4500, 5000, 5700, 6400, 7200, 8200, 9200, 10400, 11800, 13300, 15100, 18000)


class Timbre(NamedTuple):
    """The noises of a voice, measured in it."""

    hush_hz: float  # with its middle here, a noise is a "sh" for sure
    s_hz: float  # and with its middle here, an s
    bands: tuple[int, ...]  # the strength of the s in each of _BANDS_HZ, in dB


HIGH: Final = Timbre(5000, 6200, (-30, -30, -28, -22, -18, -12, -8, -5, -2, -2, -3, -10, -17, -26, -32))
MIDDLE: Final = Timbre(4600, 5600, (-26, -22, -14, -9, -4, 0, 0, -6, -6, -6, -5, -12, -18, -24, -30))
DEEP: Final = Timbre(4600, 5400, (-26, -20, -13, -5, 0, -2, -7, -8, -8, -8, -9, -18, -25, -35, -38))


class Hush(NamedTuple):
    """An s said as a "sh": from which frame to which, and how far its neighbours let it reach."""

    first: int
    last: int
    floor: int
    ceiling: int


def mend(audio: Audio, rate: int, text: str, lips: LipSync, timbre: Timbre) -> Audio:
    """The same audio, with every s that closes a syllable said as in Brazil."""
    closing = closing_s(text)
    if not closing or len(audio) < rate // 20:
        return audio
    kinds = _with_noise(lips.kinds(audio, rate)[0], audio, rate, timbre)
    mended: Audio | None = None
    for hush in _lisbon(kinds, text, closing):
        mended = audio.copy() if mended is None else mended
        _trade(mended, rate, hush, timbre)
    return audio if mended is None else mended


def closing_s(text: str) -> frozenset[int]:
    """The letters that are an s closing a syllable: e(s)pera, te(x)to, doi(s), fi(z)."""
    plain = text.lower()
    return frozenset(at for at, letter in enumerate(plain) if letter in "szx" and _closes(plain, at))


def _closes(plain: str, at: int) -> bool:
    letter, after = plain[at], plain[at + 1 : at + 2]
    if letter == "x":
        return after != "" and after in "ptcqf"
    if not after.isalpha():
        if at == 0 or not plain[at - 1].isalpha():
            return False  # a letter alone
        rest = plain[at + 1 :].lstrip(" -")
        if rest == plain[at + 1 :] or not rest[:1].isalpha():
            return True  # before a pause
        after, following = rest[0], rest[1:2]
        if after in _VOWELS or after == "h":
            return False  # "as amigas" is a z on both sides
    else:
        following = plain[at + 2 : at + 3]
        if after in _VOWELS or after in "sh":
            return False
    # Before one of these there is only one noise, and it is theirs.
    return not (after in "jx" or (after == "g" and following in _FRONT) or (after == "c" and following == "h"))


def _spelled(text: str, closing: frozenset[int]) -> tuple[list[int], list[int]]:
    """The sounds of the text, and the letter of each one (-1 for the pauses between words)."""
    plain = text.lower()
    sounds, letters = [_SILENCE], [-1]
    at = 0
    while at < len(plain):
        letter, after = plain[at], plain[at + 1 : at + 2]
        pair = _PAIRS.get(letter + after) if at not in closing else None
        said: tuple[int, ...] = ()
        if at in closing or letter == "x":
            said = (_NOISE,)
        elif pair is not None:
            said = (pair,)
        elif letter in "td" and _hushed(plain, at):
            said = (_STOP, _HUSH)
        elif letter in "cg" and after and after in _FRONT:
            said = (_SHARP if letter == "c" else _HUSH,)
        elif letter in _SOUNDS:
            said = (_SOUNDS[letter],)
        elif letter.isdigit():
            said = (_E, _STOP)  # something is said there
        if said:
            sounds += said
            letters += [at] * len(said)
        elif letters[-1] >= 0 and not letter.isalpha():
            sounds.append(_SILENCE)
            letters.append(-1)
        at += 2 if pair is not None else 1
    if letters[-1] >= 0:
        sounds.append(_SILENCE)
        letters.append(-1)
    return sounds, letters


def _hushed(plain: str, at: int) -> bool:
    """The t of "tia" and "noite", which ends in a "sh"."""
    after = plain[at + 1 : at + 2]
    return after in ("i", "í") or (after == "e" and not plain[at + 2 : at + 3].isalpha())


def _with_noise(kinds: Matrix, audio: Audio, rate: int, timbre: Timbre) -> Matrix:
    """The kinds of sound, with every noise in them: the network hears up to 8 kHz only, and the s
    of a high voice is over that."""
    window, hop = rate // 50, rate // _FRAMES
    padded = np.concatenate([np.zeros(window // 2, np.float32), audio, np.zeros(window, np.float32)])
    frames = np.lib.stride_tricks.sliding_window_view(padded, window)[::hop][: len(kinds)]
    power = np.abs(np.fft.rfft(frames * np.hanning(window), axis=1)) ** 2
    hertz = np.fft.rfftfreq(window, 1 / rate)
    above = (hertz > 1800) & (hertz < 16000)
    noise = power[:, above].sum(axis=1)
    voice = power[:, hertz <= 1800].sum(axis=1)
    middle = power[:, above] @ hertz[above] / np.maximum(noise, 1e-12)
    heard = noise > max(1e-9, float((noise + voice).max()) * _FAINT)
    share = np.clip(np.log2(noise / np.maximum(voice, 1e-12) + 1e-9), 0, 1) * heard
    hush = np.clip((timbre.s_hz - middle) / (timbre.s_hz - timbre.hush_hz), 0, 1)
    full = np.zeros((len(kinds), 2), np.float32)
    full[: len(share), 0], full[: len(share), 1] = share * (1 - hush), share * hush
    full *= (1 - kinds[:, _F])[:, None]  # an f is noise too, and the network knows it
    mixed = kinds * (1 - full.sum(axis=1))[:, None]
    mixed[:, _S] += full[:, 0]
    mixed[:, _SH] += full[:, 1]
    return np.asarray(mixed, np.float32)


def _lisbon(kinds: Matrix, text: str, closing: frozenset[int]) -> list[Hush]:
    """Every closing s that was said as a "sh"."""
    sounds, letters = _spelled(text, closing)
    if len(sounds) < 2:
        return []
    heard = np.stack([sum(kinds[:, kind] * share for kind, share in mix.items()) for mix in _HEARD], axis=1)
    way = walk(np.minimum(heard, 1).astype(np.float32), sounds)
    hiss = kinds[:, _S] + kinds[:, _SH]
    said = [owner for first, last in _noises(hiss) for owner in _owners(way, sounds, letters, first, last)]
    owned: set[int] = set()
    found: list[Hush] = []
    for index, (letter, first, last) in enumerate(said):
        if letter not in closing or letter in owned:
            continue  # the noise of another letter, or the "tch" after the s in "poste"
        owned.add(letter)
        if kinds[first:last, _SH].sum() > _ENOUGH * hiss[first:last].sum():
            floor = said[index - 1][2] if index else 0
            ceiling = said[index + 1][1] if index + 1 < len(said) else len(kinds)
            found.append(Hush(first, last, floor, ceiling))
    return found


def _noises(hiss: NDArray[np.float32]) -> list[tuple[int, int]]:
    """Where there is noise, a stumble of a frame or two forgiven."""
    noisy = np.flatnonzero(hiss > 0.4)
    if len(noisy) == 0:
        return []
    cuts = np.flatnonzero(np.diff(noisy) > 3)
    firsts, lasts = noisy[np.r_[0, cuts + 1]], noisy[np.r_[cuts, len(noisy) - 1]] + 1
    return [(int(first), int(last)) for first, last in zip(firsts, lasts, strict=True) if last - first >= _SHORTEST]


def _owners(
    way: NDArray[np.int64], sounds: list[int], letters: list[int], first: int, last: int
) -> list[tuple[int, int, int]]:
    """Whose noise it is, and from when to when: one letter, or more when they are said together."""
    inside: list[tuple[int, int]] = []  # the letters with a noise, and the frame each one begins at
    best, nearest = -1, _NEAR
    for state in range(int(way[max(0, first - _NEAR)]), int(way[min(len(way) - 1, last + _NEAR)]) + 1):
        if sounds[state] not in (_NOISE, _SHARP, _HUSH):
            continue
        frames = np.flatnonzero(way == state)
        if len(frames) == 0:
            continue
        begin, end = int(frames[0]), int(frames[-1]) + 1
        if min(last, end) - max(first, begin) >= _SHORTEST - 1:
            inside.append((letters[state], begin))
        away = max(first - end, begin - last)
        if away < nearest:
            best, nearest = letters[state], away
    if not inside:
        return [(best, first, last)] if best >= 0 else []
    begins = [first, *(max(first, begin) for _, begin in inside[1:]), last]
    return [(letter, begins[at], begins[at + 1]) for at, (letter, _) in enumerate(inside)]


def _trade(audio: Audio, rate: int, hush: Hush, timbre: Timbre) -> None:
    """The noise of an s in the place of the noise there."""
    margin = 0.04
    start, end = hush.first / _FRAMES, hush.last / _FRAMES
    begin = max(0, int((start - margin) * rate))
    part = audio[begin : int((end + margin) * rate)]
    high = _above(part, rate)
    low = part - high
    around = int(0.004 * rate)
    noise, voice = _strength(high, around), _strength(low, around)
    at = np.arange(len(part), dtype=np.float32) / rate + begin / rate
    # Sure inside; outside, for as long as there is more noise than voice.
    inside = np.clip(np.minimum(at - start, end - at) / _RAMP_S + 1, 0, 1)
    reached = np.maximum(start - _REACH_S, hush.floor / _FRAMES), np.minimum(end + _REACH_S, hush.ceiling / _FRAMES)
    near = np.clip(np.minimum(at - reached[0], reached[1] - at) / _RAMP_S + 1, 0, 1)
    share = np.maximum(inside, near * np.clip(noise / (voice + 1e-5) - 1, 0, 1)).astype(np.float32)
    level = _strength(high, int(0.008 * rate)) * _STRENGTH
    s = _noise(rate, timbre)
    s = np.resize(s[begin % (len(s) // 2) :], len(part))
    part[:] = low + high * (1 - share) + share * level * s


def _above(part: Audio, rate: int) -> Audio:
    padded = np.concatenate([part, np.zeros(rate // 50, np.float32)])
    spectrum = np.fft.rfft(padded)
    hertz = np.fft.rfftfreq(len(padded), 1 / rate)
    spectrum *= np.clip((hertz - _SPLIT_HZ * 0.85) / (_SPLIT_HZ * 0.3), 0, 1)
    return np.fft.irfft(spectrum, len(padded))[: len(part)].astype(np.float32)


def _strength(sound: Audio, around: int) -> NDArray[np.float32]:
    kernel = np.hanning(2 * around + 1)
    power = np.convolve(sound.astype(np.float64) ** 2, kernel / kernel.sum(), "same")
    return np.sqrt(np.maximum(power, 0)).astype(np.float32)


@functools.lru_cache(maxsize=4)
def _noise(rate: int, timbre: Timbre) -> Audio:
    """Two seconds of the noise of an s, of strength one."""
    white = np.random.default_rng(7).standard_normal(2 * rate)
    spectrum = np.fft.rfft(white)
    hertz = np.fft.rfftfreq(len(white), 1 / rate)
    bands = np.asarray(_BANDS_HZ, np.float64)
    # A band is as wide as it is high: the same strength over more hertz is a lower line.
    density = np.asarray(timbre.bands) - 10 * np.log10(bands / bands[0])
    decibels = np.interp(hertz, bands, density, left=-60, right=-60)
    shaped = np.fft.irfft(spectrum * 10 ** (decibels / 20), len(white))
    noise: Audio = (shaped / np.sqrt((shaped**2).mean())).astype(np.float32)
    return noise
