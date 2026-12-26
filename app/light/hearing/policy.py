"""How long to wait in silence before the turn is over.

Five things decide: the acoustic model, the words, how much was said already, the setting, and how
this person pauses. Waiting costs little, because the answer is prepared meanwhile and only held
back: docs/research/live-conversation-design.md, section 4, has the numbers.
"""

from __future__ import annotations

from collections import deque
from typing import Final

from app.light.hearing.text import is_finished, sentences, sounds_unfinished, words
from app.protocol.live import Patience

_SCALE: Final[dict[Patience, float]] = {"quick": 0.65, "balanced": 1.0, "patient": 1.7}
FINISHED_WAIT_S: Final = 0.7
PLAIN_WAIT_S: Final = 0.9  # the voice says finished, the text has no final punctuation
DOUBTFUL_WAIT_S: Final = 1.2  # the text looks finished, the voice does not
UNFINISHED_WAIT_S: Final = 1.7
_LONGEST_WAIT_S: Final = 3.4
_TELLING_STEP_S: Final = 0.12  # for each sentence before: who explains something breathes between them
_TELLING_LIMIT_S: Final = 0.5
_EARLY_STEP_S: Final = 0.18  # added when we cut the person off
_EARLY_LIMIT_S: Final = 0.7
_CALM_STEP_S: Final = 0.02  # taken back by every turn that ended well
_SHORTEST_PAUSE_S: Final = 0.2  # less than this is how words sound, not a pause


class TurnPolicy:
    """Pure: the listener tells it what happened, it answers with seconds."""

    def __init__(self, language: str = "en", patience: Patience = "balanced") -> None:
        self.language = language
        self.patience: Patience = patience
        self._extra = 0.0
        self._pauses: deque[float] = deque(maxlen=30)

    def wait(self, text: str, finished: float) -> float:
        """Seconds of silence, counted from the end of the voice, that end a turn with this text."""
        if sounds_unfinished(text, self.language):
            base = max(UNFINISHED_WAIT_S, self._own_pause())
        elif finished < 0.5:
            base = DOUBTFUL_WAIT_S if is_finished(text) else UNFINISHED_WAIT_S
        else:
            base = FINISHED_WAIT_S if is_finished(text) else PLAIN_WAIT_S
        if len(words(text)) <= 1 and not is_finished(text):
            base = max(base, 1.0)  # one loose word is often the first of a sentence
        base += min(_TELLING_LIMIT_S, _TELLING_STEP_S * (len(sentences(text)) - 1))
        return min(_LONGEST_WAIT_S, base * _SCALE[self.patience] + self._extra)

    def paused(self, seconds: float) -> None:
        """The person stopped for this long in the middle of a turn, then went on."""
        if seconds >= _SHORTEST_PAUSE_S:
            self._pauses.append(seconds)

    def cut_off(self) -> None:
        """The person went on right after we decided the turn was over."""
        self._extra = min(_EARLY_LIMIT_S, self._extra + _EARLY_STEP_S)

    def ended_well(self) -> None:
        self._extra = max(0.0, self._extra - _CALM_STEP_S)

    def _own_pause(self) -> float:
        """A little more than the longer pauses of this person."""
        if len(self._pauses) < 4:
            return 0.0
        ordered = sorted(self._pauses)
        return min(2.4, 1.2 * ordered[int(len(ordered) * 0.8)])
