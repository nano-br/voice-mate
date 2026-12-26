"""Was the phrase just said? Compares a stream of embeddings with the takes the person recorded.

No training: each take slides along the stream with dynamic time warping, so the phrase may be
said faster or slower. The score is a cosine distance, 0 for the same sound and about 1 for an
unrelated one; it is the average of the two takes that match best.
"""

from __future__ import annotations

import base64
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

import numpy as np

from app.light.wake.embedder import Embeddings

THRESHOLD: Final = 0.43  # between the farthest phrase and the closest speech of the benchmark
_WARP: Final = 0.05  # cost of stretching one step
_REST_FRAMES: Final = 19  # 1.5 s without firing again
_SETTLE_FRAMES: Final = 3  # the best match may still be improving


def pack(take: Embeddings) -> str:
    return base64.b64encode(take.astype("<f2").tobytes()).decode("ascii")


def unpack(take: str) -> Embeddings:
    return np.frombuffer(base64.b64decode(take), "<f2").reshape(-1, 96).astype(np.float32)


class _Template:
    """Subsequence DTW of one take, one stream frame at a time."""

    def __init__(self, take: Embeddings) -> None:
        self._take = take
        self.frames = len(take)  # of the stream, that the last match covers
        self.reset()

    def reset(self) -> None:
        size = len(self._take) + 1
        self._cost = [0.0] + [float("inf")] * (size - 1)
        self._length = [0.0] * size

    def push(self, frame: Embeddings) -> float:
        distance = (1.0 - self._take @ frame).tolist()
        cost, length = [0.0], [0.0]
        before, before_length = self._cost, self._length
        for index, step in enumerate(distance):
            best, steps = before[index], before_length[index]
            if before[index + 1] + _WARP < best:
                best, steps = before[index + 1] + _WARP, before_length[index + 1]
            if cost[index] + _WARP < best:
                best, steps = cost[index] + _WARP, length[index]
            cost.append(best + step)
            length.append(steps + 1.0)
        self._cost, self._length = cost, length
        self.frames = round(length[-1])
        return cost[-1] / max(length[-1], 1.0)


def distance(take: Embeddings, other: Embeddings) -> float:
    """The best match of a take inside another recording."""
    template = _Template(take)
    return min(template.push(frame) for frame in other)


@dataclass(frozen=True)
class Match:
    phrase: str
    score: float
    frames: int  # how long the phrase took, in embeddings
    ago: int  # embeddings since it ended


class WakeMatcher:
    """All the takes of one phrase."""

    def __init__(self, phrase: str, takes: Sequence[Embeddings], threshold: float = THRESHOLD) -> None:
        self.phrase = phrase
        self.threshold = threshold
        self._templates = [_Template(take) for take in takes if len(take)]
        self._best = float("inf")
        self._frames = 0
        self._waited = 0
        self._rest = 0

    def reset(self) -> None:
        for template in self._templates:
            template.reset()
        self._best, self._waited, self._rest = float("inf"), 0, 0

    def push(self, frame: Embeddings) -> Match | None:
        """One embedding. A match is given once, when it stops getting better."""
        if not self._templates:
            return None
        ranked = sorted((template.push(frame), template.frames) for template in self._templates)[:2]
        score = sum(score for score, _ in ranked) / len(ranked)
        if self._rest:
            self._rest -= 1
            return None
        if score < min(self._best, self.threshold):
            self._best, self._waited, self._frames = score, 0, ranked[0][1]
            return None
        if self._best == float("inf"):
            return None
        self._waited += 1
        if self._waited < _SETTLE_FRAMES and score < self.threshold:
            return None
        found = Match(self.phrase, self._best, self._frames, self._waited)
        self._best, self._waited, self._rest = float("inf"), 0, _REST_FRAMES
        return found
