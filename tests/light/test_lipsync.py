"""The mouth and the words of a voice that knows beforehand what it is going to say."""

from __future__ import annotations

import numpy as np
import pytest

from app.light.speaking.lipsync import Speech, planned
from app.protocol.live import MOUTH_CHANNELS, MOUTH_RATE

OPEN, WIDE, ROUND, PRESSED = 0, 1, 2, 5


def _said(signs: str, text: str, each: float = 0.1, loudness: float = 1.0) -> Speech:
    """Every sign lasts the same, and there is as much silence at both ends."""
    starts = [at * each for at in range(len(signs) + 2)]
    loud = np.full(round((len(signs) + 2) * each * 100), loudness, np.float32)
    return planned(["", *signs, ""], starts, loud, text)


def _at(speech: Speech, second: float) -> dict[int, float]:
    return dict(enumerate(speech.mouth[round(second * MOUTH_RATE)] / 255))


def test_each_sound_has_its_mouth_at_its_time() -> None:
    speech = _said("amu", "Amu")
    a, m, u = (_at(speech, at) for at in (0.15, 0.25, 0.35))
    assert a[OPEN] > 0.6 and a[OPEN] > 2 * u[OPEN]
    assert m[PRESSED] > 0.7 and m[OPEN] < 0.05
    assert u[ROUND] > 0.5 > a[ROUND]
    assert _at(speech, 0.02)[OPEN] < 0.05  # nothing is said yet


def test_a_mouth_does_not_shut_between_two_words() -> None:
    speech = _said("a a", "a a", each=0.06)
    assert speech.mouth[round(0.09 * MOUTH_RATE) : round(0.21 * MOUTH_RATE), OPEN].min() > 0.5 * 255


def test_a_sign_for_two_sounds_goes_from_one_to_the_other() -> None:
    speech = _said("I", "Ai", each=0.3)  # "ai"
    first, second = _at(speech, 0.38), _at(speech, 0.55)
    assert first[OPEN] > second[OPEN] + 0.2
    assert second[WIDE] > first[WIDE] + 0.2


def test_a_stress_already_looks_like_the_sound_it_is_for() -> None:
    speech = _said("mˈa", "Ma")
    assert _at(speech, 0.27)[OPEN] > 0.5


def test_it_is_less_open_where_the_voice_is_weaker() -> None:
    strong, weak = (_said("a", "A", loudness=loudness) for loudness in (1.0, 0.1))
    assert strong.mouth[:, OPEN].max() > 1.5 * weak.mouth[:, OPEN].max()


def test_the_words_are_where_their_sounds_are() -> None:
    #      0123456789012
    speech = _said("ˈoɪ tˈudʊ bˈeɪ̃", "Oi, tudo bem?", each=0.08)
    assert [(word.first, word.last) for word in speech.words] == [(0, 3), (4, 8), (9, 13)]
    starts = [word.start for word in speech.words]
    assert starts == pytest.approx([0.08, 5 * 0.08, 11 * 0.08], abs=0.09)
    assert len(speech.mouth) == pytest.approx(speech.words[-1].end * MOUTH_RATE, abs=0.25 * MOUTH_RATE)


def test_a_sound_that_is_not_known_looks_like_the_one_before() -> None:
    speech = _said("a?a☃a", "a", each=0.05)
    assert speech.mouth.shape[1] == MOUTH_CHANNELS
    assert _at(speech, 0.05 * 4.5)[OPEN] > 0.4


def test_a_very_long_sentence_is_followed_to_its_end() -> None:
    text = "banana " * 60
    speech = _said("banˈãna " * 60, text, each=0.02)
    assert len(speech.words) == 60
    seconds = 0.02 * (8 * 60 + 2)
    starts = np.array([word.start for word in speech.words])
    assert starts == pytest.approx(np.linspace(0.02, seconds - 0.02 * 9, 60), abs=0.12)
