"""Recording the wake phrase: is this take good, and does it sound like the others?"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from app.light.audio.clip import RATE
from app.light.audio.resample import Audio
from app.light.wake.embedder import HOP, Embedder, Embeddings
from app.light.wake.matcher import THRESHOLD, distance
from app.protocol.live import TakeVerdict

SHORTEST_S: Final = 0.45  # a syllable or two wakes up with anything
LONGEST_S: Final = 2.6
_QUIET_DB: Final = -46.0  # of the loudest part
_FEWEST: Final = 6  # embeddings in a take
_DIFFERENT: Final = 0.52  # farther than this it is another phrase
_CLOSEST: Final = 0.34  # the threshold never gets stricter than this
_LOOSEST: Final = 0.47


@dataclass(frozen=True)
class Judged:
    verdict: TakeVerdict
    take: Embeddings
    similarity: float  # 0..1, with the takes before it


def judge(embedder: Embedder, voice: Audio, before: Sequence[Embeddings]) -> Judged:
    """`voice` is the phrase alone, with a tenth of a second around it."""
    nothing = np.zeros((0, 96), np.float32)
    seconds = len(voice) / RATE - 0.15
    if seconds < SHORTEST_S:
        return Judged("too_short", nothing, 0.0)
    if seconds > LONGEST_S:
        return Judged("too_long", nothing, 0.0)
    if _loudness(voice) < _QUIET_DB:
        return Judged("too_quiet", nothing, 0.0)
    take = embedder.phrase(voice)[-max(_FEWEST, round(len(voice) / HOP)) :]
    if not before:
        return Judged("good", take, 1.0)
    apart = float(np.median([_between(take, other) for other in before]))
    similarity = float(np.clip(1.0 - apart / 0.6, 0.0, 1.0))
    return Judged("good" if apart <= _DIFFERENT else "too_different", take, similarity)


def suggested_threshold(takes: Sequence[Embeddings], sensitivity: float = 0.5) -> float:
    """Between how much this person varies and how close other speech gets. `sensitivity` goes
    from 0 (never by mistake) to 1 (never missed)."""
    middle = THRESHOLD
    if len(takes) >= 3:
        spread = [_between(a, b) for i, a in enumerate(takes) for b in takes[i + 1 :]]
        middle = float(np.clip(max(spread) + 0.10, _CLOSEST + 0.04, THRESHOLD + 0.01))
    return float(np.clip(middle + 0.10 * (sensitivity - 0.5), _CLOSEST, _LOOSEST))


def _between(first: Embeddings, second: Embeddings) -> float:
    return (distance(first, second) + distance(second, first)) / 2


def _loudness(voice: Audio) -> float:
    blocks = voice[: len(voice) // 320 * 320].reshape(-1, 320)
    return float(10 * np.log10(np.percentile((blocks**2).mean(axis=1), 90) + 1e-10))
