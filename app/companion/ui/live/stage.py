"""What the QML of the live conversation sees and asks: `stage` and `pulse` in every file.

`Stage` follows the snapshots of the service, a few per second. `Pulse` is what changes with every
frame: levels, sound waves, the mouth and the word being said.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from typing import Any, Final

from PySide6.QtCore import Property, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QGuiApplication, QMatrix4x4

from app.companion.chords import display_chord
from app.companion.contract import LiveSettings
from app.companion.live.contract import LiveService, LiveSnapshot, LiveSound, LiveTask, LiveView
from app.companion.ui.live import adjusted, labels
from app.companion.ui.live.fox.acting import Act, Mouth
from app.companion.ui.live.rows import Rows
from app.companion.ui.live.speech import Caption, SpeechFollower, mime
from app.i18n import _
from app.protocol.live import Level, Mood, SpeechEnded, SpeechTrack

log = logging.getLogger(__name__)

WAVES: Final = 16  # samples of loudness on their way
WAVE_S: Final = 0.06
_SOLVING: Final = frozenset({"model_missing", "no_cli", "signed_out"})  # by the first steps, or by a download
NEWS_MS: Final = 12_000  # how long it tells something with the conversation closed
ADJUSTED_MS = 8000
_QUIET_S: Final = 0.3  # without news of the level, the microphone is closed
_BREATH_S: Final = 0.25  # between two sentences without sound
_SOON_MS: Final = 900  # its voice usually comes before that: until then its words are not written twice
_SENTENCES: Final = re.compile(r"(?<=[.!?…])\s+|(?<=[。！？])")


class Pulse(QObject):
    moved = Signal()  # with every frame
    captioned = Signal()

    def __init__(self, clock: Callable[[], float] = time.perf_counter, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._clock = clock
        self._speech = SpeechFollower(clock)
        self._heard = self._heard_goal = self._own = 0.0
        self._heard_at = 0.0
        self._voice = 0.0  # how likely it is that the person is speaking
        self._time = 0.0
        self._wave_t = 0.0
        self._loud_out = self._loud_in = 0.0  # the loudest since the last sample
        self._out = [0.0] * WAVES
        self._in = [0.0] * WAVES
        self._mouth: Mouth = (0.0,) * 6  # type: ignore[assignment]
        self._caption = Caption()

    def sound(self, event: LiveSound) -> None:
        if isinstance(event, Level):
            self._heard_goal = event.mic
            self._voice = event.voice
            self._heard_at = self._clock()
        elif isinstance(event, SpeechTrack):
            self._speech.add(event)
        elif isinstance(event, SpeechEnded):
            self._speech.end(event)

    def forget(self) -> None:
        self._speech.forget()

    def voice(self) -> tuple[Mouth, float]:
        """For the fox: its mouth, and how loud whoever is speaking is."""
        return self._mouth, max(self._own, self._heard)

    @Slot(float)
    def advance(self, seconds: float) -> None:
        self._time += seconds
        self._mouth = self._speech.mouth()
        opened = self._mouth[0]
        self._own += (opened - self._own) * min(1.0, seconds * (28 if opened > self._own else 9))
        goal = self._heard_goal if self._clock() - self._heard_at < _QUIET_S else 0.0
        self._heard += (goal - self._heard) * min(1.0, seconds * (24 if goal > self._heard else 7))
        self._loud_out = max(self._loud_out, opened)
        self._loud_in = max(self._loud_in, goal * min(1.0, self._voice * 1.5))
        self._wave_t += seconds
        while self._wave_t >= WAVE_S:
            self._wave_t -= WAVE_S
            self._out = [self._loud_out, *self._out[:-1]]
            self._in = [self._loud_in, *self._in[:-1]]
            self._loud_out = self._loud_in = 0.0
        self.moved.emit()
        caption = self._speech.caption()
        if caption != self._caption:
            self._caption = caption
            self.captioned.emit()

    time = Property(float, lambda self: self._time, notify=moved)
    own = Property(float, lambda self: self._own, notify=moved)
    heard = Property(float, lambda self: self._heard, notify=moved)
    level = Property(float, lambda self: max(self._own, self._heard), notify=moved)
    wavesOut = Property(QMatrix4x4, lambda self: QMatrix4x4(*self._out), notify=moved)  # noqa: N815 (QML)
    wavesIn = Property(QMatrix4x4, lambda self: QMatrix4x4(*self._in), notify=moved)  # noqa: N815 (QML)
    waveShift = Property(float, lambda self: self._wave_t / WAVE_S, notify=moved)  # noqa: N815 (QML)
    caption = Property(str, lambda self: self._caption.text, notify=captioned)
    said = Property(int, lambda self: self._caption.said, notify=captioned)
    piece = Property(str, lambda self: f"{self._caption.reply}.{self._caption.piece}", notify=captioned)


class Stage(QObject):
    changed = Signal()
    # what the fox reacts to once
    noted = Signal()
    interrupted = Signal()
    finished = Signal()  # a task
    told = Signal()  # there is news, with the conversation closed

    _posted = Signal(object)
    _sounded = Signal(object)

    def __init__(
        self,
        service: LiveService,
        settings: Callable[[], LiveSettings],
        remedy: Callable[[labels.Remedy], None],
        *,
        clock: Callable[[], float] = time.perf_counter,
        parent: QObject | None = None,
    ) -> None:
        """`remedy` does something about a problem: opens the sound settings, the log..."""
        super().__init__(parent)
        self._service = service
        self._settings = settings
        self._remedy = remedy
        self.pulse = Pulse(clock, self)
        self._snapshot = service.snapshot()  # what is already there is not news
        self._noting = False
        self._last_note = ""
        self._news = ""
        self._news_seen = QTimer(self, interval=NEWS_MS, singleShot=True)
        self._news_seen.timeout.connect(lambda: self.tell(""))
        self._adjusted = ""  # the words for the last setting it changed, while they show
        self._undoable = False
        self._adjusted_seen = QTimer(self, interval=ADJUSTED_MS, singleShot=True)
        self._adjusted_seen.timeout.connect(self._forget_adjusted)
        self._clock = clock
        self._guide: str | None = None  # what it says while it shows the way, out of a conversation
        self._mimes = 0
        self._miming = QTimer(self, singleShot=True)
        self._miming.timeout.connect(self.changed)
        self._awaited = QTimer(self, singleShot=True, interval=_SOON_MS)
        self._awaited.timeout.connect(self.changed)
        self.notes = Rows(("text", "before"), self)
        self.tasks = Rows(("request", "progress", "step", "detail", "asks", "exactly", "result"), self)
        self.lines = Rows(("who", "text", "cut"), self)
        self._posted.connect(self._show, Qt.ConnectionType.QueuedConnection)
        self._sounded.connect(self.pulse.sound, Qt.ConnectionType.QueuedConnection)
        self._leave = [service.subscribe(self._posted.emit), service.subscribe_sound(self._sounded.emit)]

    def detach(self) -> None:
        for leave in self._leave:
            leave()
        self._leave = []

    @property
    def snapshot(self) -> LiveSnapshot:
        return self._snapshot

    def _forget_adjusted(self) -> None:
        self._adjusted = ""
        self.changed.emit()

    @Slot()
    def undoChange(self) -> None:  # noqa: N802 (QML)
        self._service.undo_change()

    def retranslate(self) -> None:
        self._show(self._snapshot)

    def tell(self, news: str) -> None:
        """Something the person should know, while the conversation is closed."""
        self._news = news
        if news:
            self._news_seen.start()
        self.changed.emit()
        if news or self._asking():
            self.told.emit()

    def guide(self, text: str | None, *, aloud: bool = True) -> None:
        """Words that are not of a conversation ("" = they are about to come, None = no more). Until the
        voice arrives only the lips move."""
        self._guide = text
        self._stop_miming()
        self._awaited.stop()
        models = self._service.snapshot().models  # the voice may have arrived this very moment
        if text and aloud and models.speaks:
            self._awaited.start()
            self._service.say(text)
        elif text:
            self._mime(text)
        self.changed.emit()

    @property
    def miming(self) -> bool:
        """It is saying something with the lips alone."""
        return bool(self._miming.isActive())

    def _mime(self, text: str) -> None:
        self._mimes += 1
        now = self._clock()
        at = now + _BREATH_S
        for piece, sentence in enumerate(part for part in _SENTENCES.split(text) if part):
            track = mime(sentence, at, -self._mimes, piece)
            self.pulse.sound(track)
            at += track.seconds + _BREATH_S
        self._miming.start(round((at - now) * 1000))

    def _stop_miming(self) -> bool:
        miming = self.miming
        if miming:
            self._miming.stop()
            self.pulse.forget()
        return miming

    @Slot(object)
    def _show(self, snapshot: LiveSnapshot) -> None:
        before, now = self._snapshot.view, snapshot.view
        change = snapshot.adjusted if snapshot.adjusted != self._snapshot.adjusted else None
        self._snapshot = snapshot
        if change is not None:
            language = self._settings().language
            self._adjusted = adjusted.words(change, language[:2] if language != "interface" else "en")
            self._undoable = not change.undone
            self._adjusted_seen.start()
        if now.phase != "hearing":
            self._noting = False
        news = [note for note in now.notes if note not in before.notes]
        if news and now.phase in ("hearing", "thinking"):
            self._noting = True
        if news:
            self._last_note = news[-1].text
        self.notes.show([{"id": note.id, "text": note.text, "before": note.before} for note in now.notes])
        self.tasks.show([_task_row(task) for task in now.tasks])
        self.lines.show([{"id": line.id, "who": line.who, "text": line.text, "cut": line.cut} for line in now.lines])
        self.changed.emit()
        if news:
            self.noted.emit()
        if before.phase == "speaking" and now.lines and now.lines[-1].cut and now.lines != before.lines:
            self.interrupted.emit()
        done = {task.id for task in now.tasks if task.state == "done"}
        if done - {task.id for task in before.tasks if task.state == "done"}:
            self.finished.emit()

    # --- what it shows --------------------------------------------------------------------------

    def _act(self) -> Act:
        view = self._snapshot.view
        if labels.deaf(view):
            return "muted"
        if self._miming.isActive():
            return "speaking"
        if self._trouble()[0] and view.phase in ("off", "attentive"):
            return "sorry"
        if view.phase == "asleep" and self._awake():
            return "listening"
        if view.phase == "hearing":
            return "noting" if self._noting else "listening"
        acts: dict[str, Act] = {
            "off": "idle",
            "starting": "idle",
            "asleep": "sleeping",
            "attentive": "listening",
            "thinking": "thinking",
            "speaking": "speaking",
        }
        return acts[view.phase]

    def _mood(self) -> Mood:
        """Of what it says. While it shows the way it is glad to meet the person."""
        view = self._snapshot.view
        if self.miming or (view.phase == "speaking" and not view.started_by):
            return "happy"
        return view.mood

    def _tone(self) -> str:
        """The colour of the moment (Theme.qml)."""
        view = self._snapshot.view
        if labels.deaf(view):
            return "muted"
        if self._miming.isActive():
            return "speaking"
        if self._trouble()[0]:
            return "trouble"
        return "attentive" if view.phase == "asleep" and self._awake() else view.phase

    def _asking(self) -> int:
        """The first task that waits for an answer; 0 when none does."""
        return next((task.id for task in self._snapshot.view.tasks if task.ask), 0)

    def _awake(self) -> bool:
        """It has something to say, even if nobody called it."""
        return self._snapshot.view.phase != "asleep" or bool(self._news or self._asking())

    def _heard(self) -> str:
        """What the person is saying, and what they said until the answer begins."""
        view = self._snapshot.view
        if view.partial:
            return view.partial
        if view.phase in ("hearing", "thinking") and view.lines and view.lines[-1].who == "person":
            return view.lines[-1].text
        return ""

    def _stable(self) -> int:
        view = self._snapshot.view
        return view.stable if view.partial else len(self._heard())

    def _hint(self) -> str:
        if self._guide is not None:
            return "" if self.miming or self._awaited.isActive() else self._guide  # the captions write it
        if self._snapshot.models.progress is not None:
            return _("My voice and my hearing are arriving. I'll tell you when we can talk.")
        phrases = self._snapshot.phrases
        chord = self._settings().talk_hotkey
        return labels.hint(
            self._snapshot.view, display_chord(chord) if chord else "", phrases[0].name if phrases else ""
        )

    def _trouble(self) -> tuple[str, labels.Remedy]:
        models, trouble = self._snapshot.models, self._snapshot.view.trouble
        if models.missing and not trouble:
            trouble = "model_missing"
        solving = trouble in _SOLVING and (self._guide is not None or models.progress is not None)
        return labels.trouble(trouble) if trouble and not solving else ("", "")

    def _speaking(self) -> bool:
        return self._snapshot.view.phase == "speaking" or self.miming

    name = Property(str, lambda self: self._snapshot.name, notify=changed)
    adjusted = Property(str, lambda self: self._adjusted, notify=changed)
    undoable = Property(bool, lambda self: self._undoable, notify=changed)
    phase = Property(str, lambda self: self._snapshot.view.phase, notify=changed)
    act = Property(str, _act, notify=changed)
    mood = Property(str, _mood, notify=changed)
    tone = Property(str, _tone, notify=changed)
    status = Property(str, lambda self: labels.status(self._snapshot.view), notify=changed)
    hint = Property(str, _hint, notify=changed)
    talking = Property(bool, lambda self: self._snapshot.view.open, notify=changed)
    speaking = Property(bool, _speaking, notify=changed)
    muted = Property(bool, lambda self: self._snapshot.view.muted, notify=changed)
    lowered = Property(bool, lambda self: self._snapshot.view.suspected, notify=changed)
    heard = Property(str, _heard, notify=changed)
    stable = Property(int, _stable, notify=changed)
    asleep = Property(bool, lambda self: not self._awake(), notify=changed)
    asking = Property(bool, lambda self: self._asking() != 0, notify=changed)
    askingTask = Property(int, _asking, notify=changed)  # noqa: N815 (QML)
    news = Property(str, lambda self: self._news, notify=changed)
    trouble = Property(str, lambda self: self._trouble()[0], notify=changed)
    remedyName = Property(str, lambda self: labels.remedy(self._trouble()[1]), notify=changed)  # noqa: N815 (QML)
    lastNote = Property(str, lambda self: self._last_note, notify=changed)  # noqa: N815 (QML)
    noteRows = Property(QObject, lambda self: self.notes, constant=True)  # noqa: N815 (QML)
    taskRows = Property(QObject, lambda self: self.tasks, constant=True)  # noqa: N815 (QML)
    lineRows = Property(QObject, lambda self: self.lines, constant=True)  # noqa: N815 (QML)

    def _things(self) -> str:
        """The button that opens the panel in a narrow window."""
        view = self._snapshot.view
        parts = [_("Notes: {count}").format(count=len(view.notes))] if view.notes else []
        if view.tasks:
            parts.append(_("Tasks: {count}").format(count=len(view.tasks)))
        return "  ·  ".join(parts)

    things = Property(str, _things, notify=changed)

    # --- what it can be asked -------------------------------------------------------------------

    @Slot()
    def talk(self) -> None:
        self._service.talk()

    def rest(self) -> None:
        self._service.rest()

    @Slot()
    def hush(self) -> None:
        if self._stop_miming():
            self.changed.emit()
        self._service.hush()

    @Slot(bool)
    def mute(self, muted: bool) -> None:
        self._service.mute(muted)

    @Slot(str)
    def write(self, text: str) -> None:
        if text := text.strip():
            self._service.write(text)

    @Slot()
    def clear(self) -> None:
        self.pulse.forget()
        self._service.clear()

    @Slot(int)
    def removeNote(self, note: int) -> None:  # noqa: N802 (QML)
        self._service.remove_note(note)

    @Slot(int, bool)
    def decide(self, task: int, allowed: bool) -> None:
        self._service.decide(task, allowed)

    @Slot(int)
    def cancelTask(self, task: int) -> None:  # noqa: N802 (QML)
        self._service.cancel_task(task)

    @Slot()
    def fix(self) -> None:
        """Do something about the problem that is showing."""
        if remedy := self._trouble()[1]:
            self._remedy(remedy)

    @Slot(str)
    def copy(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)

    @Slot()
    def copyNotes(self) -> None:  # noqa: N802 (QML)
        self.copy("\n".join(f"- {note.text}" for note in self._snapshot.view.notes))


def _task_row(task: LiveTask) -> dict[str, Any]:
    ask = task.ask
    return {
        "id": task.id,
        "request": task.request,
        "progress": task.state,
        "step": labels.step("waiting" if ask else task.step),
        "detail": task.detail,
        "asks": ask.what if ask else "",
        "exactly": ask.exactly if ask else "",
        "result": task.result,
    }


__all__ = ["LiveView", "Pulse", "Stage"]
