"""The s that closes a syllable, said as in Brazil by a voice that also learned the one of Lisbon."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from app.light.audio.resample import Audio
from app.light.speaking import accent
from app.light.speaking.lipsync import LipSync
from app.light.speaking.synthesizer import SupertonicVoice

RATE = 44100


@pytest.fixture(scope="module")
def lips() -> LipSync:
    return LipSync()


def _vowel(seconds: float) -> Audio:
    at = np.arange(int(seconds * RATE)) / RATE
    tones = [(harmonic * 210, 1 / harmonic**1.4) for harmonic in range(1, 14)]
    sound = sum(strength * np.sin(2 * np.pi * hertz * at) for hertz, strength in tones)
    ramp = np.minimum(1, np.minimum(at, at[::-1]) / 0.008)
    return np.asarray(0.25 * sound * ramp, np.float32)


def _noise(seconds: float, low: float, high: float) -> Audio:
    white = np.random.default_rng(3).standard_normal(int(seconds * RATE))
    spectrum = np.fft.rfft(white)
    hertz = np.fft.rfftfreq(len(white), 1 / RATE)
    spectrum[(hertz < low) | (hertz > high)] = 0
    sound = np.fft.irfft(spectrum, len(white))
    return np.asarray(0.06 * sound / sound.std(), np.float32)


def _sh(seconds: float = 0.1) -> Audio:
    return _noise(seconds, 2300, 5200)


def _s(seconds: float = 0.1) -> Audio:
    return _noise(seconds, 6000, 11000)


def _quiet(seconds: float) -> Audio:
    return np.zeros(int(seconds * RATE), np.float32)


def _middle(sound: Audio) -> float:
    """The middle of the noise, in hertz."""
    power = np.abs(np.fft.rfft(sound * np.hanning(len(sound)))) ** 2
    hertz = np.fft.rfftfreq(len(sound), 1 / RATE)
    above = hertz > 1800
    return float((power[above] * hertz[above]).sum() / power[above].sum())


def _between(sound: Audio, start: float, end: float) -> Audio:
    return sound[int(start * RATE) : int(end * RATE)]


@pytest.mark.parametrize(
    "marked",
    [
        "E[s]pera um pouco.",
        "Eu go[s]to dessa e[s]cola.",
        "O te[x]to e[x]plica.",
        "A[s] trê[s] propo[s]ta[s] de você[s].",
        "As amiga[s], a[s] coisa[s] do[s] menino[s].",
        "De[s]de Li[s]boa, o me[s]mo.",
        "Fi[z], talve[z], em pa[z]!",
        "De[s]cer as e[s]cada[s]",
        "Doi[s]-dois a dois a zero.",
        "Mais chá, os jogos e os gelo[s].",
        "Você assou a massa, a casa, o exemplo.",
        "A chave e[s]tá na caixa.",
        "O plano S, o x da que[s]tão.",
        "",
    ],
)
def test_where_an_s_closes_a_syllable(marked: str) -> None:
    text, closing = "", set()
    for letter in marked:
        if letter == "[":
            closing.add(len(text))
        elif letter != "]":
            text += letter
    assert accent.closing_s(text) == closing


def test_the_sh_of_lisbon_becomes_an_s(lips: LipSync) -> None:
    said = np.concatenate([_quiet(0.1), _vowel(0.15), _sh(), _quiet(0.06), _vowel(0.2), _quiet(0.1)])
    mended = accent.mend(said, RATE, "Espá.", lips, accent.HIGH)
    assert len(mended) == len(said)
    before, after = _between(said, 0.27, 0.33), _between(mended, 0.27, 0.33)
    assert _middle(before) < 4200
    assert _middle(after) > 7000
    # Nearly as strong, and nobody else is touched.
    assert 0.5 < after.std() / before.std() < 1.1
    np.testing.assert_allclose(_between(mended, 0, 0.21), _between(said, 0, 0.21), atol=1e-5)
    np.testing.assert_allclose(_between(mended, 0.4, 0.7), _between(said, 0.4, 0.7), atol=1e-5)


def test_the_change_does_not_click(lips: LipSync) -> None:
    said = np.concatenate([_quiet(0.1), _vowel(0.15), _sh(), _quiet(0.06), _vowel(0.2), _quiet(0.1)])
    mended = accent.mend(said, RATE, "Espá.", lips, accent.HIGH)
    edges = np.concatenate([_between(mended, 0.22, 0.26), _between(mended, 0.34, 0.38)])
    inside = _between(mended, 0.27, 0.33)
    assert np.abs(np.diff(edges)).max() < 1.5 * np.abs(np.diff(inside)).max()


def test_a_deep_voice_gets_a_deeper_s(lips: LipSync) -> None:
    said = np.concatenate([_quiet(0.1), _vowel(0.15), _sh(), _quiet(0.06), _vowel(0.2), _quiet(0.1)])
    high = accent.mend(said, RATE, "Espá.", lips, accent.HIGH)
    deep = accent.mend(said, RATE, "Espá.", lips, accent.DEEP)
    assert 5400 < _middle(_between(deep, 0.27, 0.33)) < _middle(_between(high, 0.27, 0.33)) - 800


@pytest.mark.parametrize(
    ("text", "noise"),
    [("Achá.", _sh()), ("Espá.", _s()), ("Assá.", _sh())],
    ids=["a real sh", "an s that is right", "an s that closes nothing"],
)
def test_what_is_right_is_left_alone(lips: LipSync, text: str, noise: Audio) -> None:
    said = np.concatenate([_quiet(0.1), _vowel(0.15), noise, _quiet(0.06), _vowel(0.2), _quiet(0.1)])
    assert accent.mend(said, RATE, text, lips, accent.HIGH) is said


def test_the_tch_after_an_s_stays(lips: LipSync) -> None:
    """ "Poste": the s is one noise, and the t before an e at the end is another."""
    said = np.concatenate([_quiet(0.1), _vowel(0.15), _sh(), _quiet(0.05), _sh(0.07), _vowel(0.12), _quiet(0.1)])
    mended = accent.mend(said, RATE, "Oste.", lips, accent.HIGH)
    assert _middle(_between(mended, 0.27, 0.33)) > 7000
    np.testing.assert_allclose(_between(mended, 0.40, 0.70), _between(said, 0.40, 0.70), atol=1e-5)


@pytest.mark.parametrize("text", ["", "...", "10", "Dois.", "çs"])
def test_any_text_and_any_sound_are_safe(lips: LipSync, text: str) -> None:
    for sound in (_quiet(0), _quiet(0.02), _quiet(0.5), _sh(0.3), _vowel(0.3)):
        assert len(accent.mend(sound, RATE, text, lips, accent.HIGH)) == len(sound)


def test_only_portuguese_is_mended(lips: LipSync, monkeypatch: pytest.MonkeyPatch) -> None:
    said = np.concatenate([_vowel(0.15), _sh(), _quiet(0.06), _vowel(0.2)])

    class Maker:
        def __init__(self, _config: object) -> None:
            pass

        def generate(self, _text: str, _config: object) -> SimpleNamespace:
            return SimpleNamespace(samples=said, sample_rate=RATE)

    parts = "OfflineTtsSupertonicModelConfig", "OfflineTtsModelConfig", "OfflineTtsConfig"
    fake = SimpleNamespace(
        OfflineTts=Maker, GenerationConfig=SimpleNamespace, **{part: lambda **_options: None for part in parts}
    )
    monkeypatch.setitem(sys.modules, "sherpa_onnx", fake)
    voice = SupertonicVoice(Path("nowhere"), 1, lips)

    def spoken(language: str) -> Audio:
        [audio] = voice.speak("Espá.", language).sound
        return audio

    spanish, portuguese = spoken("es"), spoken("pt")
    assert _middle(_between(spanish, 0.17, 0.23)) < 4200
    high = _middle(_between(portuguese, 0.17, 0.23))
    voice.tune(6, 1.0, 1.0)
    deep = _middle(_between(spoken("pt"), 0.17, 0.23))
    assert high > 7000 > deep > 5400
