"""Follows a conversation: when a turn starts, what is being said, when it ends, who interrupts.

A state machine that only counts samples. It asks for decodes (`Job`) and gets them back later
(`deliver`), so a test can drive a whole conversation without a microphone or a model:

    idle -> talking <-> quiet -> idle        a turn, its pauses and its end
    idle -> suspect -> talking or idle       a voice while the assistant is speaking

Finished sentences leave the turn while the person is still talking (`Sentence`): that is what lets
the assistant think along. docs/research/live-conversation-design.md, section 4, has the numbers.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Literal, Protocol

from app.light.audio.clip import RATE
from app.light.hearing.draft import Draft, samples
from app.light.hearing.policy import TurnPolicy
from app.light.hearing.recognizer import Transcript
from app.light.hearing.text import begins_inside, echoes, is_backchannel, is_stop, letters, words
from app.light.hearing.voice import SpeechGate, VoiceWindow
from app.protocol.live import Message, Partial, Paused, Resumed, Sentence, SpeechStarted, Suspected, TurnEnded

PREROLL: Final = samples(0.30)  # kept from before the voice: soft first consonants
LOOK: Final = samples(0.096)  # silence that makes us read what was said: it may be the end
PAUSE: Final = samples(0.22)  # and this much is told as a pause, so the answer can be prepared
RESUME: Final = samples(0.096)
REAL_VOICE: Final = samples(0.16)  # shorter than this is a click
FIRST_PARTIAL: Final = samples(1.2)  # earlier than this the models guess
SHORTEST_INTERVAL: Final = samples(0.4)  # between rolling decodes
NOISE_WAIT: Final = samples(0.5)
GIVE_UP: Final = samples(6.0)  # the decode never came back
CHECK_AFTER: Final = samples(0.42)  # of a suspected interruption
CHECK_AGAIN: Final = samples(0.25)
CHECKS: Final = 4
ENOUGH: Final = 5  # letters said over the assistant that are worth stopping for; less is a grunt
IGNORE: Final = samples(1.0)  # after a false alarm, the same run of voice is left alone
LEAD_WAIT: Final = samples(1.2)  # only the wake phrase was said: the request may still come
SOON: Final = samples(1.2)  # going on this soon after the end of a turn means we were hasty

JobKind = Literal["check", "pause", "rolling"]


@dataclass(frozen=True)
class Job:
    """Decode this stretch of clean audio. Kinds are in order of urgency."""

    id: int
    kind: JobKind
    turn: int
    start: int
    end: int
    turn_start: int  # the turn detector listens from here


@dataclass(frozen=True)
class Heard:
    job: Job
    transcript: Transcript
    finished: float = 1.0  # only for pauses: how complete the turn sounds
    seconds: float = 0.0  # what the decode took
    failed: bool = False  # nothing was understood because something broke


@dataclass(frozen=True)
class Playing:
    """What the assistant is saying right now."""

    reply: int
    text: str  # the last words that left the loudspeaker, and the next ones
    remaining: float  # seconds
    asks: bool  # it ends with a question


class Speaker(Protocol):
    def playing(self) -> Playing | None: ...

    def interrupt(self, position: int) -> None:
        """A real interruption that began at this sample: stop talking."""


@dataclass
class _Suspicion:
    start: int
    reply: int
    checks: int = 0
    asked: int = 0  # position of the last check
    waiting: bool = False
    closing: bool = False


@dataclass
class _Turn:
    number: int
    start: int
    draft: Draft
    announced: bool = False
    sentences: int = 0  # already told
    asked: int = 0  # position of the last rolling decode
    rolling: bool = False
    pause: int = 0  # where the voice stopped
    verdict: tuple[float, float] | None = None  # (finished, wait) once the pause was decoded
    paused: bool = False  # the companion knows about this pause
    decode_ms: int = 0


class TurnListener:
    def __init__(
        self,
        *,
        emit: Callable[[Message], None],
        submit: Callable[[Job], None],
        time_of: Callable[[int], float],
        speaker: Speaker,
        policy: TurnPolicy,
        interruptions: bool = True,
    ) -> None:
        self._emit = emit
        self._submit = submit
        self._time_of = time_of
        self._speaker = speaker
        self.policy = policy  # both may change during a conversation
        self.interruptions = interruptions
        self.gate = SpeechGate()
        self._state: Literal["idle", "talking", "quiet", "suspect"] = "idle"
        self._turn = _Turn(0, 0, Draft(0))
        self._doubt = _Suspicion(0, 0)
        self._jobs = 0
        self._interval = SHORTEST_INTERVAL
        self._now = 0
        self._ignore_until = 0
        self._ended: int | None = None
        self._floor = 0
        self._lead: tuple[str, ...] = ()

    @property
    def open(self) -> bool:
        return self._state in ("talking", "quiet")

    def reset(self, floor: int = 0, lead: tuple[str, ...] = ()) -> None:
        """Muted, or the conversation closed: forget the open turn, and the clock, which starts again
        with the microphone. After a wake phrase, the next turn may begin with it: `lead` is how it is
        spelled and `floor` where it starts."""
        self._floor, self._lead = floor, lead
        self._now = self._ignore_until = 0
        self.gate.reset()
        if self._state == "suspect":
            self._emit(Suspected(self._doubt.reply, False))
        self._state = "idle"
        self._ended = None

    def close(self) -> None:
        """The microphone is about to start again: what was read so far is all there is of this turn."""
        if self.open:
            if self._state == "talking":
                self._turn.pause = self._now
            self._close(self._now)
        self.reset()

    # --- the clock: one voice window every 32 ms ---------------------------------------------

    def hear(self, window: VoiceWindow) -> None:
        self.gate.push(window)
        if self.gate.active and self.open:
            self._turn.draft.spoke(self.gate.run_start, self.gate.voice_end)
        now = self._now = window.end
        if self._state == "idle":
            self._wait_for_voice(now)
        elif self._state == "suspect":
            self._watch_suspicion(now)
        elif self._state == "talking":
            self._follow(now)
        else:
            self._wait_for_end(now)

    def _wait_for_voice(self, now: int) -> None:
        if not self.gate.active or now < self._ignore_until:
            return
        playing = self._speaker.playing()
        if playing is None:
            self._open(self.gate.run_start)
            self._follow(now)
        elif self.interruptions:
            self._doubt = _Suspicion(self.gate.run_start, playing.reply)
            self._state = "suspect"
            self._emit(Suspected(playing.reply, True))

    def _open(self, voice_start: int) -> None:
        if self._ended is not None:
            if voice_start - self._ended < SOON:
                self.policy.cut_off()
            else:
                self.policy.ended_well()
            self._ended = None
        start = max(self._floor, voice_start - PREROLL)
        self._turn = _Turn(self._turn.number + 1, start, Draft(start, self._lead), asked=start)
        self._lead = ()
        self._state = "talking"

    def _follow(self, now: int) -> None:
        turn = self._turn
        if not turn.announced and self.gate.voiced >= REAL_VOICE:
            turn.announced = True
            self._emit(SpeechStarted(turn.number, self._time_of(turn.start + PREROLL)))
        if self.gate.active:
            if not turn.rolling and now - turn.asked >= self._interval and now - turn.draft.segment >= FIRST_PARTIAL:
                turn.rolling = True
                turn.asked = now
                self._ask("rolling", turn.draft.segment, now)
        elif self.gate.quiet(now) >= LOOK:
            turn.pause = self.gate.voice_end
            turn.verdict, turn.paused = None, False
            turn.asked = now  # this decode is also the next rolling one
            self._state = "quiet"
            self._ask("pause", turn.draft.segment, now)

    def _wait_for_end(self, now: int) -> None:
        turn = self._turn
        if self.gate.active:
            if self.gate.voiced >= RESUME:
                self.policy.paused((self.gate.run_start - turn.pause) / RATE)
                if turn.paused:
                    self._emit(Resumed(turn.number))
                self._state = "talking"
            return
        self._tell_pause(now)
        quiet = now - turn.pause
        if turn.verdict is None:
            if quiet >= GIVE_UP:
                self._close(now)
        elif quiet >= (samples(turn.verdict[1]) if turn.draft.text else LEAD_WAIT if turn.draft.lead else NOISE_WAIT):
            self._close(now)

    def _tell_pause(self, now: int) -> None:
        """Once it was read and it lasts: a breath between two words is not worth telling."""
        turn = self._turn
        if turn.paused or turn.verdict is None or now - turn.pause < PAUSE:
            return
        finished, wait = turn.verdict
        text = turn.draft.text
        if text:
            turn.paused = True
            self._emit(Paused(turn.number, text, finished, self._time_of(turn.pause), wait))

    def _close(self, now: int) -> None:
        turn = self._turn
        self._state = "idle"
        text = turn.draft.text
        if turn.announced or text:
            started, ended = self._time_of(turn.start + PREROLL), self._time_of(turn.pause)
            self._emit(TurnEnded(turn.number, text, started, ended, turn.decode_ms))
        if text:
            self._ended = now

    def _ask(self, kind: JobKind, start: int, end: int, turn_start: int | None = None) -> None:
        self._jobs += 1
        begin = self._turn.start if turn_start is None else turn_start
        self._submit(Job(self._jobs, kind, self._turn.number, start, end, begin))

    # --- decodes coming back -------------------------------------------------------------------

    def deliver(self, heard: Heard) -> None:
        job = heard.job
        if job.kind == "check":
            if self._state == "suspect" and job.start == max(0, self._doubt.start - PREROLL):
                self._judge(heard)
            return
        turn = self._turn
        if job.kind == "rolling":
            self._interval = max(SHORTEST_INTERVAL, samples(3 * heard.seconds))
        if job.turn != turn.number or not self.open:
            return
        if job.kind == "rolling":
            turn.rolling = False
        turn.decode_ms = round(heard.seconds * 1000)
        if job.end >= turn.draft.reached and not heard.failed:
            self._understand(job, heard.transcript)
            if turn.draft.again:  # it skipped part of the speech
                turn.rolling = turn.rolling or job.kind == "rolling"
                self._ask(job.kind, turn.draft.segment, job.end)
                return
        if job.kind == "pause" and self._state == "quiet" and turn.verdict is None:
            turn.verdict = (heard.finished, self.policy.wait(turn.draft.text, heard.finished))
            self._tell_pause(self._now)

    def _understand(self, job: Job, transcript: Transcript) -> None:
        turn = self._turn
        for sentence in turn.draft.read(job.start, job.end, transcript):
            self._emit(Sentence(turn.number, turn.sentences, sentence))
            turn.sentences += 1
        text = turn.draft.text
        if text and (turn.draft.changed or job.kind == "pause") and job.end - turn.start >= FIRST_PARTIAL:
            self._emit(Partial(turn.number, text, turn.draft.stable))

    # --- while the assistant is speaking -------------------------------------------------------

    def _watch_suspicion(self, now: int) -> None:
        doubt = self._doubt
        if self._speaker.playing() is None:  # this is simply the next turn
            self._adopt(now)
            return
        if doubt.waiting:
            if now - doubt.asked >= GIVE_UP:
                self._dismiss(now)
            return
        quiet = not self.gate.active and self.gate.quiet(now) >= PAUSE
        if quiet and self.gate.voiced < RESUME:
            self._dismiss(now)
        elif quiet or now - doubt.start >= CHECK_AFTER + CHECK_AGAIN * doubt.checks:
            doubt.waiting, doubt.asked = True, now
            doubt.closing = quiet
            doubt.checks += 1
            start = max(0, doubt.start - PREROLL)
            self._ask("check", start, now, start)

    def _judge(self, heard: Heard) -> None:
        doubt, now = self._doubt, heard.job.end
        doubt.waiting = False
        playing = self._speaker.playing()
        if playing is None:
            self._adopt(now)
            return
        text = heard.transcript.text
        spoken = words(text)
        language = self.policy.language
        last = doubt.closing or doubt.checks >= CHECKS
        if len(spoken) == 1 and not last and spoken[0] in words(playing.text):
            return  # a word the reply has too: the next check tells whose it is
        if is_stop(text, language) and not begins_inside(text, playing.text):
            self._interrupt(now)
        elif not spoken:
            if last:
                self._dismiss(now)
        elif echoes(text, playing.text):
            self._dismiss(now)
        elif is_backchannel(text, language):
            if doubt.closing and playing.asks and playing.remaining < 0.9:
                return  # "yes" over the end of a question is the answer: adopted when it ends
            if last:
                self._dismiss(now)
        elif letters(text) >= ENOUGH:
            self._interrupt(now)
        elif last:
            self._dismiss(now)

    def _interrupt(self, now: int) -> None:
        self._speaker.interrupt(self._doubt.start)
        self._take(now)

    def _adopt(self, now: int) -> None:
        """The reply ended by itself meanwhile: nothing was interrupted."""
        self._emit(Suspected(self._doubt.reply, False))
        self._take(now)

    def _take(self, now: int) -> None:
        self._open(self._doubt.start)
        self._follow(now)

    def _dismiss(self, now: int) -> None:
        self._emit(Suspected(self._doubt.reply, False))
        self._state = "idle"
        self._ignore_until = now + IGNORE if self.gate.active else now
