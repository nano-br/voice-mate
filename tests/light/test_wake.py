"""The wake phrase: warping, one match per phrase, and confirming it by its words."""

from __future__ import annotations

import numpy as np
import pytest

from app.light.hearing.text import resemblance
from app.light.wake.enroll import suggested_threshold
from app.light.wake.matcher import THRESHOLD, WakeMatcher, distance, pack, unpack

_ROOM = np.random.default_rng(5)


def unit(rows: np.ndarray) -> np.ndarray:
    return np.asarray(rows / np.linalg.norm(rows, axis=1, keepdims=True), np.float32)


def sound(frames: int) -> np.ndarray:
    return unit(_ROOM.standard_normal((frames, 96)))


def said_again(phrase: np.ndarray, noise: float = 0.05, stretch: float = 1.0) -> np.ndarray:
    at = np.minimum(np.arange(round(len(phrase) * stretch)) / stretch, len(phrase) - 1).astype(int)
    return unit(phrase[at] + noise * _ROOM.standard_normal((len(at), 96)))


PHRASE = sound(14)
TAKES = [said_again(PHRASE) for _ in range(3)]


def matches(matcher: WakeMatcher, stream: np.ndarray) -> list[float]:
    return [found.score for frame in stream if (found := matcher.push(frame))]


def test_the_phrase_is_found_once_inside_other_speech() -> None:
    stream = np.concatenate([sound(40), said_again(PHRASE), sound(40)])
    assert len(matches(WakeMatcher("mate", TAKES), stream)) == 1


@pytest.mark.parametrize("stretch", [0.8, 1.25])
def test_it_may_be_said_faster_or_slower(stretch: float) -> None:
    stream = np.concatenate([sound(20), said_again(PHRASE, stretch=stretch), sound(20)])
    assert len(matches(WakeMatcher("mate", TAKES), stream)) == 1


def test_other_speech_does_not_match() -> None:
    assert matches(WakeMatcher("mate", TAKES), sound(600)) == []


def test_a_match_tells_how_long_ago_and_how_long_the_phrase_was() -> None:
    matcher = WakeMatcher("mate", TAKES)
    stream = np.concatenate([sound(20), said_again(PHRASE), sound(20)])
    at, found = next((i, found) for i, frame in enumerate(stream) if (found := matcher.push(frame)))
    assert at - found.ago == pytest.approx(33, abs=1)
    assert found.frames == pytest.approx(14, abs=2)


def test_a_phrase_without_takes_never_matches() -> None:
    assert matches(WakeMatcher("empty", []), sound(50)) == []


def test_takes_survive_the_trip_to_the_companion() -> None:
    back = unpack(pack(TAKES[0]))
    assert distance(TAKES[0], back) < 0.001


def test_the_threshold_follows_how_much_the_person_varies() -> None:
    steady = suggested_threshold(TAKES)
    varied = suggested_threshold([said_again(PHRASE, noise=0.09) for _ in range(3)])
    assert steady < varied <= THRESHOLD + 0.01
    assert suggested_threshold(TAKES, 1.0) > steady > suggested_threshold(TAKES, 0.0) - 0.001


@pytest.mark.parametrize(
    "heard, same",
    [
        ("Ei, meu parceiro.", True),
        ("E aí meu parceiro, que horas são?", True),
        ("Hey mel parceiro", True),
        ("Ei, meu dinheiro!", False),
        ("Bom dia, tudo bem?", False),
        ("eu preciso me preparar para sair", False),
    ],
)
def test_the_words_confirm_what_the_sound_suggested(heard: str, same: bool) -> None:
    assert (resemblance("Ei, meu parceiro!", heard) >= 0.72) is same
