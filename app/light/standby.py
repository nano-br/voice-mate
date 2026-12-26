"""Waiting for the wake phrase, and recording the takes of a new one.

The sound of every phrase is compared all the time somebody speaks, which costs almost nothing. A
match is only a suspicion: the recognizer then reads those two seconds, and what it understood has
to look like what it had understood when the person recorded the phrase.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

from app.light.audio.clip import RATE, ClipBuffer
from app.light.audio.resample import Audio
from app.light.hearing.recognizer import Transcript
from app.light.hearing.text import resemblance
from app.light.hearing.voice import SpeechGate, VoiceWindow
from app.light.wake.embedder import HOP, Embedder
from app.light.wake.enroll import LONGEST_S, Judged, judge, suggested_threshold
from app.light.wake.matcher import Match, WakeMatcher, pack, unpack
from app.protocol.live import Enroll, Take, WakePhrase

log = logging.getLogger(__name__)

SAME_WORDS: Final = 0.72  # resemblance of a real phrase; a rhyme gives about 0.69
_ALONE: Final = 0.05  # how much stricter the sound has to be when there are no words to confirm it
_LEAD: Final = int(0.5 * RATE)  # heard again from this long before the voice
_TAIL: Final = int(1.2 * RATE)  # and until this long after it
_AROUND: Final = int(0.35 * RATE)  # read around a match
_MARGIN: Final = int(0.1 * RATE)  # kept around a recorded take
_TAKE_ENDS: Final = int(0.55 * RATE)  # silence that ends a take: a phrase may have a comma
_NOBODY: Final = 8 * RATE  # nothing said for this long: the recording gives up

Recognize = Callable[[Audio, Callable[[Transcript | None], object]], None]  # None = nobody could read it


@dataclass(frozen=True)
class Suspect:
    """A match with the words the recognizer read in it."""

    match: Match
    start: int
    end: int
    transcript: Transcript | None  # None = its sound has to be enough


@dataclass(frozen=True)
class Recorded:
    """A take with the words the recognizer read in it."""

    phrase: str
    judged: Judged
    seconds: float
    threshold: float
    transcript: Transcript


@dataclass(frozen=True)
class Wakened:
    phrase: str
    score: float  # 0..1, higher is better
    start: int  # where the phrase begins in the clean audio
    end: int
    words: tuple[str, ...]  # how the recognizer spells it


class Standby:
    def __init__(self, embedder: Embedder, recognize: Recognize) -> None:
        self._embedder = embedder
        self._recognize = recognize
        self._gate = SpeechGate()
        self._phrases: dict[str, WakePhrase] = {}
        self._matchers: list[WakeMatcher] = []
        self._certain: dict[str, float] = {}  # the score from which the sound alone is enough
        self._origin = 0  # where the audio given to the embedder begins
        self._fed = 0  # and how far it goes
        self._frames = 0
        self._listening = False
        self._recording: Enroll | None = None
        self._since = -1
        self._first = -1

    @property
    def recording(self) -> bool:
        return self._recording is not None

    def configure(self, phrases: Sequence[WakePhrase], sensitivity: float) -> None:
        self._phrases = {phrase.id: phrase for phrase in phrases if phrase.takes}
        self._matchers = []
        for phrase in self._phrases.values():
            takes = [unpack(take) for take in phrase.takes]
            limit = (phrase.threshold or suggested_threshold(takes)) + 0.1 * (sensitivity - 0.5)
            certain = self._certain[phrase.id] = limit - _ALONE
            self._matchers.append(WakeMatcher(phrase.id, takes, limit if any(phrase.heard) else certain))
        self._listening = False

    def reset(self) -> Take | None:
        """The microphone starts again, or listens to something else. A take that was being recorded is
        lost, and somebody is waiting for it."""
        self._gate.reset()
        self._listening = False
        lost, self._recording = self._recording, None
        return Take(lost.phrase, "nothing_heard") if lost is not None else None

    def record(self, command: Enroll) -> None:
        """Listen for one take, or stop doing it."""
        self._recording = command if command.action == "start" else None
        self._since = self._first = -1
        self._gate.reset()
        self._listening = False

    def hear(self, window: VoiceWindow, clip: ClipBuffer) -> Take | Suspect | None:
        """A window of the clean microphone. What needs no recognition is returned at once; the rest
        comes back later through `recognize`."""
        self._gate.push(window)
        if self._recording is not None:
            return self._record(self._recording, window.end, clip)
        return self._watch(window.end, clip)

    # --- the phrase ----------------------------------------------------------------------------

    def _watch(self, now: int, clip: ClipBuffer) -> Suspect | None:
        if not self._matchers:
            return None
        if not self._listening:
            if not self._gate.active:
                return None
            self._listening = True
            self._embedder.reset()
            for matcher in self._matchers:
                matcher.reset()
            self._origin = self._fed = max(clip.start, self._gate.run_start - _LEAD)
            self._frames = 0
        elif self._gate.quiet(now) > _TAIL:
            self._listening = False
            return None
        found: Suspect | None = None
        for frame in self._embedder.push(clip.read(self._fed, now)):
            self._frames += 1
            for matcher in self._matchers:
                match = matcher.push(frame)
                if match is not None:
                    found = self._suspect(match, self._origin + self._frames * HOP, now, clip) or found
        self._fed = now
        return found

    def _suspect(self, match: Match, position: int, now: int, clip: ClipBuffer) -> Suspect | None:
        end = position - match.ago * HOP
        start = end - match.frames * HOP
        if not any(self._phrases[match.phrase].heard):
            return Suspect(match, start, end, None)
        audio = clip.read(start - _AROUND, now)
        self._recognize(audio, lambda transcript: Suspect(match, start, end, transcript))
        return None

    def confirm(self, suspect: Suspect) -> Wakened | None:
        phrase = self._phrases.get(suspect.match.phrase)
        if phrase is None:
            return None
        spelled = tuple(words for words in phrase.heard if words)
        if suspect.transcript is None:
            log.info("wake phrase: sound %.3f, no words", suspect.match.score)
            same = suspect.match.score <= self._certain[phrase.id]
        else:
            likeness = max((resemblance(words, suspect.transcript.text) for words in spelled), default=1.0)
            log.info("wake phrase: sound %.3f, words %.2f", suspect.match.score, likeness)
            same = likeness >= SAME_WORDS
        if not same:
            return None
        return Wakened(phrase.id, round(1.0 - suspect.match.score, 3), suspect.start, suspect.end, spelled)

    # --- recording one -------------------------------------------------------------------------

    def _record(self, command: Enroll, now: int, clip: ClipBuffer) -> Take | None:
        if self._since < 0:
            self._since = now
        gate = self._gate
        if gate.active and self._first < 0:
            self._first = gate.run_start
        if self._first < 0:
            if now - self._since < _NOBODY:
                return None
            self._recording = None
            return Take(command.phrase, "nothing_heard")
        endless = now - self._first > (LONGEST_S + 1.0) * RATE
        if gate.quiet(now) < _TAKE_ENDS and not endless:
            return None
        self._recording = None
        voice = clip.read(self._first - _MARGIN, gate.voice_end + _MARGIN)
        seconds = (gate.voice_end - self._first) / RATE
        before = [unpack(take) for take in command.takes]
        judged = judge(self._embedder, voice, before)
        self._listening = False
        if judged.verdict not in ("good", "too_different"):
            return Take(command.phrase, judged.verdict, seconds=round(seconds, 2))
        threshold = suggested_threshold([*before, judged.take])
        self._recognize(
            voice, lambda heard: Recorded(command.phrase, judged, seconds, threshold, heard or Transcript())
        )
        return None

    @staticmethod
    def take(recorded: Recorded) -> Take:
        judged = recorded.judged
        return Take(
            recorded.phrase,
            judged.verdict,
            pack(judged.take),
            recorded.transcript.text,
            round(judged.similarity, 3),
            round(recorded.seconds, 2),
            round(recorded.threshold, 3),
        )
