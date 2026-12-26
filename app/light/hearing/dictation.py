"""Writes down everything the person says until they end it, however long the pauses.

Time stands still while nobody speaks: only the voice and a little silence around it are kept. To the
recognizer, a long thought in the middle of a sentence is then a breath, and it costs nothing.

The text is ready while the person speaks, and every pause is read at once: when they end the
dictation, most of the time there is nothing left to do.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from app.light.audio.clip import RATE, ClipBuffer
from app.light.audio.resample import Audio
from app.light.hearing.draft import Draft, samples
from app.light.hearing.listener import FIRST_PARTIAL, LOOK, PREROLL, SHORTEST_INTERVAL
from app.light.hearing.recognizer import Transcript
from app.light.hearing.voice import WINDOW, SpeechGate, VoiceWindow
from app.protocol.live import DictationEnded, DictationOpened, DictationText, Message

KEPT_SILENCE: Final = samples(0.6)
LAST_WORD: Final = samples(0.4)  # the keys are often pressed before the last word is over
NOBODY: Final = samples(120)  # a dictation that was forgotten ends by itself
LONGEST: Final = samples(30 * 60)


@dataclass(frozen=True)
class Stretch:
    """Audio to decode: [start, end) in the time of the dictation."""

    start: int
    end: int
    urgent: bool  # the person stopped: it may be all there is


class Dictation:
    def __init__(
        self,
        number: int,
        *,
        emit: Callable[[Message], None],
        submit: Callable[[Stretch, Audio], None],
        clock: Callable[[], float],
    ) -> None:
        self.number = number
        self.listening = True
        self._emit = emit
        self._submit = submit
        self._clock = clock
        self._clip = ClipBuffer()
        self._gate = SpeechGate()
        self._draft = Draft(0)
        self._silence: deque[tuple[float, Audio]] = deque(maxlen=PREROLL // WINDOW + 1)  # not kept, until a voice comes
        self._heard = 0  # samples of the microphone, silence included
        self._alone = 0  # since the last voice
        self._asked = 0  # how far the decodes asked for go
        self._again: Stretch | None = None  # what is read once more, because part of it was skipped
        self._rolling = False
        self._interval = SHORTEST_INTERVAL
        self._left: int | None = None  # samples it still listens to, once the person ended it
        self._stopped = 0.0
        self._ended = False

    # --- the microphone ------------------------------------------------------------------------

    def hear(self, voice: float, audio: Audio) -> None:
        """The next window: how likely it is to be speech, and its sound."""
        if not self.listening:
            return
        if not self._heard:
            self._emit(DictationOpened(self.number))
        self._heard += len(audio)
        self._alone += len(audio)
        if self._quiet() and voice < self._gate.on:
            self._silence.append((voice, audio))
        else:
            for before in self._silence:
                self._keep(*before)
            self._silence.clear()
            self._keep(voice, audio)
            self._follow()
        if self._gate.active:
            self._alone = 0
        if self._left is not None:
            self._left -= len(audio)
            if self._left <= 0 or self._said():
                self.stop()
        elif self._alone >= NOBODY or self._heard >= LONGEST:
            self.stop()

    def _quiet(self) -> bool:
        """Nobody has been speaking for a while."""
        return self._silent_for(KEPT_SILENCE)

    def _said(self) -> bool:
        """The last word is over: this is more than the silence inside of a word."""
        return self._silent_for(LOOK)

    def _silent_for(self, silence: int) -> bool:
        gate = self._gate
        return not gate.active and (not gate.voice_end or gate.quiet(self._clip.end) >= silence)

    def _keep(self, voice: float, audio: Audio) -> None:
        self._clip.append(audio)
        self._gate.push(VoiceWindow(self._clip.end, voice))
        if self._gate.active:
            self._draft.spoke(self._gate.run_start, self._gate.voice_end)

    def _follow(self) -> None:
        now, gate = self._clip.end, self._gate
        if gate.active:
            due = now - self._asked >= self._interval and now - self._draft.segment >= FIRST_PARTIAL
            if due and not self._rolling:
                self._rolling = True
                self._ask(urgent=False)
        elif gate.voice_end > self._asked and gate.quiet(now) >= LOOK:
            self._ask(urgent=True)

    def _ask(self, *, urgent: bool) -> None:
        self._asked = self._clip.end
        self._draft.segment = start = max(self._draft.segment, self._clip.start)
        stretch = Stretch(start, self._asked, urgent)
        if self._draft.again:
            self._again = stretch
        self._submit(stretch, self._clip.read(start, self._asked))

    # --- the text ------------------------------------------------------------------------------

    def deliver(self, stretch: Stretch, transcript: Transcript | None, seconds: float) -> None:
        """A decode came back, or failed: then the next one brings the same words."""
        if not stretch.urgent:
            self._rolling = False
            self._interval = max(SHORTEST_INTERVAL, samples(3 * seconds))
        if stretch is self._again:
            self._again = None
        if stretch.end >= self._draft.reached:
            if transcript is None:
                self._draft.reached = stretch.end
            else:
                self._draft.read(stretch.start, stretch.end, transcript)
                if self._draft.changed and self.listening:
                    self._emit(DictationText(self.number, self._draft.text, self._draft.stable))
                if self._draft.again:
                    self._ask(urgent=True)
        self._end()

    def finish(self) -> None:
        """The person ended it. A word that is still being said is heard until its end."""
        if self._said():
            self.stop()
        elif self._left is None:
            self._left = LAST_WORD

    def stop(self) -> None:
        """The microphone is not needed any more; the text comes when all of it was read."""
        if not self.listening:
            return
        self.listening = False
        self._stopped = self._clock()
        if self._gate.voice_end > self._asked:
            self._ask(urgent=True)
        self._end()

    def cancel(self) -> None:
        """Nobody wants the text."""
        self.listening = False
        self._ended = True

    def give_up(self) -> None:
        """Nothing more can be read: what there is has to be enough."""
        self.stop()
        self._tell()

    def _end(self) -> None:
        if not (self.listening or self._again or self._draft.reached < self._gate.voice_end):
            self._tell()

    def _tell(self) -> None:
        if not self._ended:
            self._ended = True
            wait = round((self._clock() - self._stopped) * 1000)
            self._emit(DictationEnded(self.number, self._draft.text, round(self._heard / RATE, 2), wait))
