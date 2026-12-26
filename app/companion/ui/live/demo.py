"""A conversation that was written before: no engine, no network, no microphone.

For the pictures and the film of the documentation, and to try the window. `DemoLive.play_to` walks
along the script; `MOMENTS` are the points worth a picture.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Final, Literal

from app.companion.live.contract import (
    CallPhrase,
    LiveAsk,
    LiveLine,
    LiveNote,
    LiveSnapshot,
    LiveSound,
    LiveTask,
    LiveView,
    TaskStep,
)
from app.companion.ui.demo_controller import FakeLiveService
from app.companion.ui.live.speech import mime
from app.protocol.live import Level, SpeechEnded

Moment = Literal["attentive", "hearing", "corrected", "thinking", "speaking", "asks", "result", "asleep"]

_LEVEL_S: Final = 0.05
_WORDS_PER_S: Final = 2.9


@dataclass(frozen=True)
class Sentence:
    """Something the person says, and the note it leaves (`corrects`: it changes the last one)."""

    text: str
    note: str = ""
    corrects: bool = False


@dataclass(frozen=True)
class Script:
    name: str
    asks: tuple[Sentence, ...]
    answer: tuple[str, ...]  # piece by piece
    task: str
    steps: tuple[tuple[TaskStep, str], ...]
    permission: str
    exactly: str
    allows: str
    allowed: tuple[str, ...]
    result: str


ENGLISH: Final = Script(
    name="Ruby",
    asks=(
        Sentence(
            "I'm presenting the new onboarding to the whole team this Friday at three.",
            "Presentation on Friday at 3 pm",
        ),
        Sentence("It has to fit in ten minutes, so keep it to five slides.", "Five slides, ten minutes"),
        Sentence("Sorry, not Friday, it's Thursday.", "Presentation on Thursday at 3 pm", corrects=True),
        Sentence("Can you get last month's numbers from the report?"),
    ),
    answer=(
        "Thursday at three, five slides.",
        "I'm already looking for last month's numbers, and I'll tell you as soon as I have them.",
    ),
    task="Get last month's numbers from the report",
    steps=(("searching", "report"), ("reading", "onboarding-november.xlsx"), ("thinking", "")),
    permission="I found them. Can I add the numbers to your presentation?",
    exactly="Edit  Documents\\onboarding.pptx",
    allows="Yes, go ahead.",
    allowed=("Done.", "Sign-ups grew eighteen percent, and I put that on the second slide."),
    result="Sign-ups grew 18% in November and seven out of ten people finished the onboarding, up from five. "
    "The numbers are on slide 2 of the presentation.",
)


@dataclass
class _Reel:
    """What happens and when."""

    at: float = 0.0
    view: LiveView = LiveView()
    beats: list[tuple[float, LiveView | LiveSound]] = field(default_factory=list)
    moments: dict[Moment, float] = field(default_factory=dict)
    ids: int = 0

    def next_id(self) -> int:
        self.ids += 1
        return self.ids

    def show(self, **changes: object) -> None:
        self.view = replace(self.view, **changes)  # type: ignore[arg-type]
        self.beats.append((self.at, self.view))

    def wait(self, seconds: float) -> None:
        self.at += seconds

    def mark(self, moment: Moment, later: float = 0.0) -> None:
        self.moments[moment] = self.at + later

    def hear(self, seconds: float, loud: float) -> None:
        """Levels of the microphone while the person speaks, or is silent."""
        steps = max(1, round(seconds / _LEVEL_S))
        for i in range(steps):
            syllable = abs((i * 0.31) % 1.0 - 0.5) * 2
            level = loud * (0.45 + 0.55 * syllable) * (0.8 + 0.2 * ((i * 7) % 5) / 4)
            self.beats.append((self.at + i * _LEVEL_S, Level(mic=level, voice=1.0 if loud > 0.1 else 0.0)))


def _reel(script: Script, clock_start: float) -> _Reel:
    reel = _Reel()
    reel.show(phase="starting")
    reel.wait(0.9)
    reel.show(phase="attentive")
    reel.hear(1.6, 0.02)
    reel.mark("attentive", 1.4)
    reel.wait(1.6)

    said = ""
    for sentence in script.asks:
        words = sentence.text.split(" ")
        for i in range(len(words)):
            now = said + " ".join(words[: i + 1])
            stable = len(said) + len(" ".join(words[: max(0, i - 1)]))
            reel.show(phase="hearing", partial=now, stable=stable)
            reel.hear(1 / _WORDS_PER_S, 0.75)
            reel.wait(1 / _WORDS_PER_S)
        said += sentence.text + " "
        reel.show(partial=said.strip(), stable=len(said) - 1)
        if sentence.note:
            notes = reel.view.notes
            if sentence.corrects:
                first = notes[0]
                notes = (LiveNote(first.id, sentence.note, first.text), *notes[1:])
            else:
                notes = (*notes, LiveNote(reel.next_id(), sentence.note))
            reel.wait(0.35)
            reel.show(notes=notes)
            reel.mark("corrected" if sentence.corrects else "hearing", 0.8)
        reel.hear(0.45, 0.02)
        reel.wait(0.45)

    line = LiveLine(reel.next_id(), "person", said.strip())
    reel.show(phase="thinking", partial="", stable=0, lines=(*reel.view.lines, line))
    reel.mark("thinking", 0.6)
    reel.wait(1.1)
    task = LiveTask(reel.next_id(), script.task, step="searching")
    _speak(reel, 1, script.answer, clock_start, tasks=(task,), moment="speaking")

    for step, detail in script.steps:
        task = replace(task, step=step, detail=detail)
        reel.show(phase="attentive", tasks=(task,))
        reel.wait(1.5)
    _speak(
        reel,
        2,
        (script.permission,),
        clock_start,
        tasks=(replace(task, ask=LiveAsk(script.permission, script.exactly)),),
        moment="asks",
    )
    reel.show(phase="attentive")
    reel.wait(0.8)
    reel.show(phase="hearing", partial=script.allows, stable=len(script.allows))
    reel.hear(0.9, 0.7)
    reel.wait(1.2)
    line = LiveLine(reel.next_id(), "person", script.allows)
    working = replace(task, step="writing", detail=script.exactly.split("\\")[-1])
    reel.show(phase="thinking", partial="", stable=0, lines=(*reel.view.lines, line), tasks=(working,))
    reel.wait(1.8)
    done = replace(working, state="done", detail="", result=script.result)
    _speak(reel, 3, script.allowed, clock_start, tasks=(done,), moment="result")
    reel.show(phase="attentive")
    reel.wait(3.0)
    reel.show(phase="asleep")
    reel.mark("asleep", 2.0)
    reel.wait(5.0)
    return reel


def _speak(
    reel: _Reel,
    reply: int,
    pieces: tuple[str, ...],
    clock_start: float,
    *,
    tasks: tuple[LiveTask, ...],
    moment: Moment,
) -> None:
    line = LiveLine(reel.next_id(), "assistant", " ".join(pieces))
    reel.show(phase="speaking", lines=(*reel.view.lines, line), tasks=tasks)
    for i, text in enumerate(pieces):
        track = mime(text, clock_start + reel.at + 0.05, reply, i)
        reel.beats.append((reel.at, track))
        if i == len(pieces) - 1:
            reel.mark(moment, track.seconds * 0.62)
        reel.wait(track.seconds + 0.12)
    reel.beats.append((reel.at, SpeechEnded(reply, "finished", clock_start + reel.at)))


class DemoLive(FakeLiveService):
    """A `LiveService` that only knows its script. Call `play_to` often, or once per picture."""

    def __init__(self, script: Script = ENGLISH, *, clock: Callable[[], float] = time.perf_counter) -> None:
        super().__init__(LiveSnapshot(name=script.name, phrases=(CallPhrase("demo", script.name),)))
        self._reel = _reel(script, clock())
        self._next = 0

    @property
    def seconds(self) -> float:
        return self._reel.at

    def when(self, moment: Moment) -> float:
        return self._reel.moments[moment]

    def play_to(self, at: float) -> None:
        beats = self._reel.beats
        while self._next < len(beats) and beats[self._next][0] <= at:
            _at, what = beats[self._next]
            self._next += 1
            if isinstance(what, LiveView):
                self.publish(view=what)
            else:
                self.sound(what)
