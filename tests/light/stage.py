"""A conversation written down: words with times become voice windows and decodes, no model needed."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from app.light.audio.clip import RATE
from app.light.hearing.listener import Heard, Job, Playing, TurnListener
from app.light.hearing.policy import TurnPolicy
from app.light.hearing.recognizer import Transcript, Word
from app.light.hearing.voice import WINDOW, VoiceWindow
from app.protocol.live import Message


def say(text: str, at: float, pace: float = 0.3) -> list[Word]:
    """The words of `text`, one every `pace` seconds. "..." is a second of silence."""
    spoken: list[Word] = []
    for token in text.split():
        if token == "...":
            at += 1.0
            continue
        spoken.append(Word(token, at, at + pace * 0.92))
        at += pace
    return spoken


@dataclass
class Reply:
    """What the assistant is saying, on the same clock."""

    start: float
    end: float
    text: str
    number: int = 1


@dataclass
class Stage:
    """Plays a script through a listener and keeps what comes out, with its time."""

    words: list[Word]
    replies: list[Reply] = field(default_factory=list)
    decode_seconds: float = 0.12
    decode_of: dict[str, float] = field(default_factory=dict)  # by kind of job, when they differ
    finished: Callable[[str], float] = lambda text: 0.9
    hears: Callable[[list[Word]], list[Word]] = lambda words: words
    noise: list[tuple[float, float]] = field(default_factory=list)  # sounds without words
    language: str = "en"
    breaks: str = ""  # the kind of job that cannot be decoded
    events: list[tuple[float, Message]] = field(default_factory=list)
    jobs: list[Job] = field(default_factory=list)
    cut_at: float | None = None  # when the reply was interrupted

    def __post_init__(self) -> None:
        self.now = 0.0
        self._pending: list[tuple[float, Heard]] = []
        self.policy = TurnPolicy(self.language)
        self.listener = TurnListener(
            emit=lambda event: self.events.append((self.now, event)),
            submit=self._decode,
            time_of=lambda position: position / RATE,
            speaker=self,
            policy=self.policy,
        )

    def playing(self) -> Playing | None:
        for reply in self.replies:
            if reply.start <= self.now < min(reply.end, self.cut_at or reply.end):
                return Playing(reply.number, reply.text, reply.end - self.now, reply.text.rstrip().endswith("?"))
        return None

    def interrupt(self, position: int) -> None:
        self.cut_at = self.now

    def another_microphone(self, words: list[Word]) -> None:
        """Its clock starts again, and nobody is speaking."""
        self.now, self.words, self.replies, self._pending = 0.0, words, [], []

    def _decode(self, job: Job) -> None:
        self.jobs.append(job)
        first, last = job.start / RATE, job.end / RATE
        inside = [w for w in self.words if w.start >= first - 0.02 and w.start + 0.12 <= last]
        heard = [Word(w.text, w.start - first, w.end - first) for w in self.hears(inside)]
        transcript = Transcript(" ".join(w.text for w in heard), tuple(heard))
        seconds = self.decode_of.get(job.kind, self.decode_seconds)
        result = Heard(job, transcript, self.finished(transcript.text), seconds)
        if job.kind == self.breaks:
            result = Heard(job, Transcript(), 1.0, seconds, failed=True)
        self._pending.append((self.now + seconds, result))

    def run(self, until: float) -> Stage:
        position = round(self.now * RATE)
        while self.now < until:
            position += WINDOW
            self.now = position / RATE
            middle = self.now - WINDOW / RATE / 2
            loud = any(w.start <= middle < w.end + 0.03 for w in self.words)
            loud = loud or any(start <= middle < end for start, end in self.noise)
            self.listener.hear(VoiceWindow(position, 0.95 if loud else 0.02))
            for ready, heard in [item for item in self._pending if item[0] <= self.now]:
                self._pending.remove((ready, heard))
                self.listener.deliver(heard)
        return self

    def of[M: Message](self, kind: type[M]) -> list[M]:
        return [event for _, event in self.events if isinstance(event, kind)]

    def when(self, kind: type[Message]) -> list[float]:
        return [at for at, event in self.events if isinstance(event, kind)]
