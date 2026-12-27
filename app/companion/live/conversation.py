"""A live conversation: what the person says goes to the talker, what it answers goes to the voice.

A state machine without threads or processes: news from the engine, the talker and the tasks come
in as events, commands go out through three ports, and `changed` gets the view when it is another
one. Everything runs on one thread.

An answer goes through these moments:

    held      the person paused and probably finished: it is written and synthesized ahead
    muffled   somebody began to speak before it was heard: it waits to know if it was only noise
    heard     its first piece reached the loudspeaker: from here on, stopping it is an interruption

What a task found or asked counts as told when the person heard it, not when the talker got it: a
result with the first words of the talker, a question when most of it was said. Only after that can
a "yes" of theirs allow anything, and it must have one meaning: a question goes to the talker alone,
one at a time, and is asked again when a result was told before they answered.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Final, Literal, Protocol

from app.companion.live import prompts
from app.companion.live.contract import (
    LiveAsk,
    LiveLine,
    LiveNote,
    LivePhase,
    LivePhrases,
    LiveTask,
    LiveView,
    StartedBy,
    TaskState,
)
from app.companion.live.notes import Notebook
from app.companion.live.reply import (
    Decided,
    Goodbye,
    Kept,
    NotesWritten,
    Part,
    Piece,
    ReplyReader,
    SettingAsked,
    TaskAsked,
)
from app.companion.live.talker import Finished, TalkerDown, TalkerEvent, TalkerTrouble, Wrote
from app.companion.live.tasks import TaskAsks, TaskEnded, TaskNews, TaskStepped
from app.protocol.live import (
    EngineActivity,
    Fault,
    FaultCode,
    Hush,
    Interrupted,
    Level,
    Message,
    Mood,
    Partial,
    Paused,
    Release,
    Resumed,
    Say,
    Sentence,
    SetActivity,
    SetMuted,
    SpeechEnded,
    SpeechStarted,
    SpeechTrack,
    Stage,
    Suspected,
    TurnEnded,
    Woke,
)

log = logging.getLogger(__name__)

SURE_ENOUGH: Final = 0.5  # `Paused.finished` from which it is worth answering ahead
AHEAD_S: Final = 0.8  # below that, the answer is only asked this long before the turn ends
GREET_AFTER_S: Final = 1.6  # called and nothing else was said
FILL_AFTER_S: Final = 1.1  # a word to fill the silence while the answer does not come: its sound is ready
NOT_FOR_US: Final = 3  # turns in a row without an answer: they are talking to somebody else, or it is a television
TELL_AFTER_S: Final = 0.8  # of silence, before telling what a task found
REST_AFTER_S: Final[dict[StartedBy, float]] = {"phrase": 20.0, "person": 180.0}
STILL_THERE_S: Final = 600.0  # a result wakes the assistant up only while the person is probably around
KEPT_LINES: Final = 60
_MICROPHONE: Final[frozenset[FaultCode]] = frozenset(("microphone_missing", "microphone_denied", "microphone_failed"))


class EnginePort(Protocol):
    def send(self, message: Message) -> None: ...


class TalkerPort(Protocol):
    def wake(self) -> bool: ...

    def listen(self, sentence: str) -> None: ...

    def answer(self, answer: int, message: str) -> None: ...

    def stop_answering(self) -> bool:
        """True when it had not even seen the last message."""
        ...


class TasksPort(Protocol):
    def start(self, task: int, request: str) -> None: ...

    def decide(self, task: int, allowed: bool) -> None: ...

    def cancel(self, task: int) -> None: ...


@dataclass(frozen=True)
class Refused:
    """A change of a setting that could not be made: news for the talker to tell."""

    why: str
    task: int = 0


@dataclass(frozen=True)
class Arrived:
    """What another Claude Code conversation answered: news for the talker to tell."""

    title: str
    text: str
    task: int = 0


@dataclass
class _Reply:
    id: int  # for the engine: another one when it is said again
    answer: int  # for the talker; 0 when the words are ours
    asked: str  # everything the person said that it answers
    held: bool
    since: float
    ended: float = 0.0  # when the voice of the person stopped
    muffled: bool = False
    heard: bool = False
    written: bool = False
    goodbye: bool = False
    reader: ReplyReader = field(default_factory=ReplyReader)
    pieces: list[Piece] = field(default_factory=list)
    fillers: int = 0  # how many of them are ours, said before the first of the talker
    began: int = -1  # the piece being heard
    spoken: list[str] = field(default_factory=list)
    promises: list[TaskAsked | Decided | SettingAsked | Kept] = field(default_factory=list)  # done when heard
    tells: tuple[TaskAsks | TaskEnded | Refused | Arrived, ...] = ()  # the news it brings: results, or one question
    may_allow: TaskAsks | None = None  # the question they had heard, and not answered, when they spoke
    recount: bool = False  # what else its message told the talker
    cut: str | None = None
    changes: tuple[str, ...] = ()

    def asks_within(self, heard: str) -> bool:
        """Most of what the talker asked is in what was heard: its last question, when it has more than one."""
        if not self.written:
            return False  # the question may still come
        left, most = _letters(heard), False
        for index, piece in enumerate(self.pieces):
            if index >= self.fillers and piece.text.rstrip("\"'”’») ").endswith(("?", "？")):
                most = left * 2 >= _letters(piece.text)
            left -= _letters(piece.text)
        return most


class Conversation:
    def __init__(
        self,
        engine: EnginePort,
        talker: TalkerPort,
        tasks: TasksPort,
        phrases: LivePhrases,
        clock: Callable[[], float],
        changed: Callable[[LiveView], None],
        today: Callable[[], datetime | None] = lambda: None,
        adjust: Callable[[str, str], str] = lambda key, value: "settings cannot be changed from here",
        keep: Callable[[str, bool], str] = lambda text, forget: "rules cannot be kept from here",
        route: Callable[[str], str | None] = lambda _text: None,
    ) -> None:
        self._engine = engine
        self._talker = talker
        self._tasks = tasks
        self._phrases = phrases
        self._clock = clock
        self._changed = changed
        self._today = today
        self._adjust = adjust
        self._keep = keep
        self._route = route  # words that are not for the talker, and what to answer then
        self._changes: list[str] = []  # settings that changed since the talker was last told
        self.view = LiveView()
        self._ready = False
        self._hears = False  # sooner than it understands: what is said meanwhile is not lost
        self._activity: EngineActivity = "off"
        self._standby = False
        self._lent = False  # the microphone, to the interface
        self._by: StartedBy = "person"
        self._muted = False
        self._held = False  # by a dictation
        self._suspected = False
        self._mood: Mood = ""
        self._fault: FaultCode | Literal[""] = ""  # of the engine
        self._down: TalkerTrouble | Literal[""] = ""
        # the person
        self._turn = 0  # the open one; 0 between turns
        self._partial = ("", 0)
        self._before = ""  # what they said before going on, when the answer to it was not heard
        self._again = False  # the talker was already asked about this
        self._doubt: tuple[float, str] | None = None  # when to answer a pause that does not sound like the end
        self._cut: str | None = None  # what was heard of the answer they interrupted
        self._quiet = 0.0  # since when nobody says anything
        self._not_for_us = 0
        self._greet_at: float | None = None
        # the assistant
        self._reply: _Reply | None = None
        self._replies = self._answers = 0
        self._lines: list[LiveLine] = []
        self._line = 0
        self._notebook = Notebook()
        self._writing = ""  # an unfinished line of notes
        self._recount = False  # the talker has to be told the notes as they are
        self._works: dict[int, LiveTask] = {}
        self._work = 0  # the last one: a number is never used again
        self._news: list[TaskAsks | TaskEnded | Refused | Arrived] = []  # of the tasks, not told yet
        self._call = False  # some of it came after the last conversation: worth waking up for
        self._hushed = False  # they want silence: the news wait for them to speak, or for something new
        self._questions: dict[int, TaskAsks] = {}  # what each task waits for, by its number
        self._asked: TaskAsks | None = None  # the question the person heard last, and did not answer yet

    @property
    def open(self) -> bool:
        """The person can talk now."""
        return self._activity == "live"

    # --- what the person does in the interface --------------------------------------------------

    def start(self, by: StartedBy = "person") -> None:
        """Begins to listen, or stays awake."""
        self._hushed = False
        if self._activity != "live":
            self._by = by
            self._down = ""
            self._not_for_us = 0
            self._lent = False
            self._talker.wake()
            self._go("live")
            self._greet_at = self._clock() + GREET_AFTER_S if by == "phrase" else None
        elif by == "person":
            self._by = by
        self._quiet = self._clock()
        self._show()

    def rest(self) -> None:
        """The conversation is over: wait for the phrase again, or close the microphone."""
        self._silence()
        self._forget_turn()
        self._again, self._cut = False, None
        self._call = False  # they closed it knowing what there was
        if self._asked is not None:  # a "yes" of the next conversation is not to a question of this one
            self._ask_again(self._asked)
        self._greet_at = None
        self._suspected = False
        self._mood = ""
        self._quiet = self._clock()
        self._go("standby" if self._standby else "off")
        self._show()

    def wait_for_phrase(self, on: bool) -> None:
        """The person wants to be able to call it, or not any more."""
        self._standby = on
        if self._activity != "live":
            self._go("standby" if on else "off")
        self._show()

    def mute(self, muted: bool) -> None:
        self._muted = muted
        self._tell_engine()
        if muted and self._turn:
            self._forget_turn()
            self._nothing_said()
        self._show()

    def hold(self, held: bool) -> None:
        """The person is dictating into another window: none of it is for the companion."""
        if held == self._held:
            return
        self._held = held
        if held:
            self._greet_at = None
            self._forget_turn()
            self._silence()
        self._quiet = self._clock()
        self._tell_engine()
        self._show()

    def write(self, text: str) -> None:
        """Typed instead of spoken: the same as a turn."""
        text = text.strip()
        if not text:
            return
        self.start()
        self._greet_at = None
        self._silence()
        self._add_line("person", text)
        if not self._routed(text):
            self._ask(text, held=False)
        self._show()

    def _routed(self, text: str) -> bool:
        if (answer := self._route(text)) is None:
            return False
        self._silence()  # whatever the talker prepared for these words is not for them
        self._before = ""
        self._speak(answer)
        return True

    def hush(self) -> None:
        """The stop button."""
        self._silence()
        self._hushed = True
        self._quiet = self._clock()
        self._show()

    def say(self, text: str) -> None:
        """Words of the interface, in the voice of the assistant. It does not open the microphone."""
        self._silence()
        self._speak(text)
        self._show()

    def lend_microphone(self, on: bool) -> None:
        """The interface needs it open, to record a phrase or to show that it works: meanwhile
        nobody talks to the assistant."""
        if on and self._activity == "live":
            self.rest()
        self._lent = on
        self._tell_engine()
        self._show()

    def heard_from(self, title: str, text: str) -> None:
        """Another conversation answered."""
        self._news.append(Arrived(title, text))
        self._call, self._hushed = True, False
        self._show()

    def settings_changed(self, lines: list[str]) -> None:
        """ "key = value" of each, for the talker to know what is in force."""
        self._changes += lines

    @property
    def answering(self) -> bool:
        return self._reply is not None

    def remove_note(self, note: int) -> None:
        self._recount |= self._notebook.remove(note)
        self._show()

    def decide(self, task: int, allowed: bool) -> None:
        """The person's answer to what a task asked."""
        work = self._works.get(task)
        if work is None or work.ask is None:
            return
        self._forget_ask(task)
        self._works[task] = replace(work, ask=None)
        self._tasks.decide(task, allowed)
        self._show()

    def cancel_task(self, task: int) -> None:
        work = self._works.get(task)
        if work is not None and work.state == "working":
            self._forget_ask(task)
            self._works[task] = replace(work, state="cancelled", ask=None)
            self._tasks.cancel(task)
            self._show()

    def clear(self) -> None:
        """A new subject: nothing of this conversation is kept. The talker has to start again too."""
        self._silence()
        self._again, self._cut = False, None
        for work in self._works.values():
            if work.state == "working":
                self._tasks.cancel(work.id)
        self._lines.clear()
        self._notebook.clear()
        self._works.clear()
        self._news.clear()
        self._questions.clear()
        self._asked = None
        self._call = False
        self._writing, self._recount = "", False
        self._show()

    def said(self, me: str) -> str:
        """The last things that were said; `me` is the assistant."""
        return "\n".join(f"{'They' if line.who == 'person' else me}: {line.text}" for line in self._lines[-14:])

    def so_far(self) -> str:
        """For a talker that starts in the middle of the conversation: it counts its notes from here."""
        parts = [self.said("You")]
        if notes := self._notebook.tell():
            parts += ["Your notes, with their numbers:", notes]
        if self._asked is not None:
            parts += ["You asked them this, and they have not answered it:", _in_words(self._asked)]
        self._recount = False
        return "\n".join(parts).strip()

    # --- from the engine ------------------------------------------------------------------------

    def engine_event(self, event: Message) -> None:
        match event:
            case Stage():
                self._staged(event)
            case Fault():
                self._fault = event.code
            case Level() if self._fault in _MICROPHONE:  # it is back
                self._fault = ""
            case Woke() if self._ready and not self._lent:
                self.start("phrase")
            case SpeechStarted():
                self._speech_started(event.turn)
            case Partial() if event.text.strip():
                self._partial = (event.text, event.stable)
                self._words_came(event.text)
            case Sentence():
                self._words_came(event.text, whole=False)
                self._talker.listen(event.text)
            case Paused() if event.text.strip():
                self._paused(event)
            case Resumed():
                self._doubt = None
            case TurnEnded():
                self._turn_ended(event)
            case Suspected():
                self._suspected = event.on
            case Interrupted():
                self._interrupted(event)
            case SpeechTrack():
                self._track(event)
            case SpeechEnded():
                if self._reply is not None and self._reply.id == event.reply and event.how == "finished":
                    self._over(self._reply)
            case _:
                return
        self._show()

    def _staged(self, event: Stage) -> None:
        ready, self._ready = self._ready, event.stage == "ready"
        heard, self._hears = self._hears, event.able("hear")
        if self._ready and not ready:
            self._fault = ""
        if self._hears and not heard:
            self._tell_engine()
        elif heard and not self._hears:  # whatever was going on ended there
            self._silence()
            self._forget_turn()
        if event.stage == "missing":
            self._fault = "model_missing"
        elif event.stage == "failed":
            self._fault = self._fault or "internal"

    def _speech_started(self, turn: int) -> None:
        self._turn, self._doubt = turn, None
        self._partial = ("", 0)
        self._mood = ""
        reply = self._reply
        if reply is None or reply.held or reply.muffled:
            return
        if reply.heard:  # both began at the same time: the person has the floor
            self._engine.send(Hush(reply.id))
            self._stop(reply, " ".join(reply.spoken))
        elif reply.asked or reply.answer:
            reply.muffled = True
            self._engine.send(Hush(reply.id))
        else:
            self._silence()

    def _words_came(self, text: str, whole: bool = True) -> None:
        """There is something in this turn: an answer that does not count on it is not wanted."""
        reply = self._reply
        if reply is None:
            return
        if reply.muffled or (reply.held and whole and not _same(reply.asked, _join(self._before, text))):
            self._take_back(reply)

    def _paused(self, event: Paused) -> None:
        self._partial = (event.text, len(event.text))
        self._words_came(event.text)
        if self._reply is not None:
            return
        if event.finished >= SURE_ENOUGH:
            self._ask(_join(self._before, event.text), held=True)
        else:
            self._doubt = (event.at + event.wait - AHEAD_S, event.text)

    def _turn_ended(self, event: TurnEnded) -> None:
        self._forget_turn()
        if not event.text.strip():
            self._nothing_said()
            return
        self._quiet = self._clock()
        self._greet_at = None
        self._hushed = False
        self._words_came(event.text)
        if self._routed(event.text):
            self._add_line("person", event.text)
            return
        reply = self._reply
        if reply is not None and not reply.held and not _same(reply.asked, event.text):
            # The answer to something else, typed meanwhile or said just before in a turn too short to be announced.
            if reply.heard:
                self._engine.send(Hush(reply.id))
                self._stop(reply, " ".join(reply.spoken))
            else:
                self._take_back(reply)
            reply = None
        self._add_line("person", event.text)
        text, self._before = _join(self._before, event.text), ""
        if reply is None:
            reply = self._ask(text, held=False)
        else:
            reply.held, reply.since = False, self._clock()
            self._engine.send(Release(reply.id))
            if reply.written and not reply.pieces:
                self._over(reply)
        reply.ended = event.ended

    def _nothing_said(self) -> None:
        """It was only noise, or it does not count."""
        reply = self._reply
        if reply is not None and reply.held:  # prepared for words that do not count
            self._take_back(reply)
            reply = None
        if reply is not None:
            if reply.muffled:
                self._replies += 1
                reply.id, reply.muffled, reply.since = self._replies, False, self._clock()
                for index in range(len(reply.pieces)):
                    self._say(reply, index)
                if reply.written:
                    self._complete(reply)
        elif self._before:  # it was taken for words, and what they had asked still waits
            before, self._before = self._before, ""
            self._ask(before, held=False)
        elif self._greet_at is not None and not self._tellable():
            self._greet()

    def _interrupted(self, event: Interrupted) -> None:
        reply = self._reply
        if reply is None or reply.id != event.reply:
            return
        self._tell(reply, event.heard)
        self._stop(reply, event.heard)

    def _track(self, event: SpeechTrack) -> None:
        reply = self._reply
        if reply is None or reply.id != event.reply:
            return
        self._fault = ""
        if event.piece == reply.began:  # it goes on, after it had to wait for its sound
            return
        reply.began = event.piece
        if not reply.heard:
            reply.heard = True
            self._again = False
            self._keep_promises(reply)
            self._add_line("assistant", "")
            if reply.ended:
                log.info("answered %.2f s after the voice stopped", event.at - reply.ended)
        if event.piece >= reply.fillers:
            self._not_for_us = 0
        reply.spoken.append(event.text)
        self._tell(reply, " ".join(reply.spoken[:-1]))
        self._lines[-1] = replace(self._lines[-1], text=" ".join(reply.spoken))
        if event.piece < len(reply.pieces) and reply.pieces[event.piece].mood:
            self._mood = reply.pieces[event.piece].mood

    # --- from the talker ------------------------------------------------------------------------

    def talker_event(self, event: TalkerEvent) -> None:
        reply = self._reply
        match event:
            case Wrote(answer=0):
                self._down = ""
                *lines, self._writing = (self._writing + event.text).split("\n")
                self._notebook.write("\n".join(lines))
            case Finished(answer=0):
                if event.stopped:
                    self._recount = True  # it may have counted a note we did not get
                else:
                    self._notebook.write(self._writing)
                self._writing = ""
            case Wrote():
                self._down = ""
                if reply is not None and reply.answer == event.answer:
                    self._read(reply, reply.reader.push(event.text))
            case Finished():
                if reply is not None and reply.answer == event.answer and not reply.written:
                    self._read(reply, reply.reader.finish(whole=not event.stopped))
                    self._complete(reply)
            case TalkerDown():
                self._talker_down(event)
        self._show()

    def _read(self, reply: _Reply, parts: list[Part]) -> None:
        for part in parts:
            match part:
                case Piece():
                    reply.pieces.append(part)
                    self._say(reply, len(reply.pieces) - 1)
                case TaskAsked() | Decided() | SettingAsked() | Kept():
                    reply.promises.append(part)
                    if reply.heard:
                        self._keep_promises(reply)
                case NotesWritten():
                    self._notebook.write(part.text)
                case Goodbye():
                    reply.goodbye = True

    def _talker_down(self, event: TalkerDown) -> None:
        log.warning("the talker cannot answer: %s %s", event.trouble, event.detail)
        self._down = event.trouble
        reply = self._reply
        if reply is None or reply.written:
            return
        if reply.held:  # they are still speaking: it is asked again at the end of the turn
            self._take_back(reply)
            self._again = False
        else:
            reply.answer, reply.tells = 0, ()  # the news will be told another time
            self._again = False
            self._read(reply, [Piece(self._phrases.trouble(event.trouble), "sorry")])
            self._complete(reply)

    # --- from the tasks -------------------------------------------------------------------------

    def task_event(self, event: TaskNews) -> None:
        work = self._works.get(event.task)
        if work is None or work.state != "working":
            return
        match event:
            case TaskStepped():
                self._forget_ask(work.id)
                self._works[work.id] = replace(work, step=event.step, detail=event.detail, ask=None)
            case TaskAsks():
                self._forget_ask(work.id)
                self._works[work.id] = replace(work, ask=LiveAsk(event.what, event.exactly))
                self._questions[work.id] = event
                self._news.append(event)
                self._call, self._hushed = True, False
            case TaskEnded():
                self._forget_ask(work.id)
                state: TaskState = "done" if event.worked else "failed"
                self._works[work.id] = replace(work, state=state, ask=None, result=event.text)
                self._news.append(event)
                self._call, self._hushed = True, False
        self._show()

    # --- the clock ------------------------------------------------------------------------------

    def tick(self) -> None:
        now = self._clock()
        busy = self._held or self._lent  # with a dictation, or with the interface
        around = now - self._quiet < STILL_THERE_S
        if self._activity == "standby" and self._call and self._news and around and not busy:
            self.start("phrase")
            self._greet_at = None
        if self._doubt is not None and self._reply is None and now >= self._doubt[0]:
            asked, self._doubt = _join(self._before, self._doubt[1]), None
            self._ask(asked, held=True)
        if self._activity != "live" or self._turn or not self._ready or busy:
            return
        reply = self._reply
        if reply is None:
            if self._greet_at is not None and now >= self._greet_at:
                self._greet()
            elif self._tellable() and not self._hushed and not self._down and now - self._quiet >= TELL_AFTER_S:
                self._greet_at = None  # what there is to tell says hello: a "yes" after a greeting would be to which?
                self._ask("", held=False)
            elif now - self._quiet >= REST_AFTER_S[self._by] and not self._working:
                self.rest()
        elif reply.answer and not reply.held and not reply.pieces and not reply.written:
            if now - reply.since >= FILL_AFTER_S and (filler := self._phrases.filler()):
                reply.fillers = 1
                self._read(reply, [Piece(filler)])
        self._show()

    # --- steps ----------------------------------------------------------------------------------

    @property
    def _working(self) -> bool:
        """The person waits for something: what a task asked does not count, now it waits for them."""
        return any(work.state == "working" and work.ask is None for work in self._works.values())

    def _go(self, activity: EngineActivity) -> None:
        if activity != self._activity:
            self._activity = activity
            self._tell_engine()

    def _forget_turn(self) -> None:
        self._turn, self._partial, self._doubt = 0, ("", 0), None

    def _tell_engine(self) -> None:
        """What the microphone is for. Said twice, it changes nothing there."""
        if self._hears:
            self._engine.send(SetActivity("standby" if self._lent and self._activity == "off" else self._activity))
            self._engine.send(SetMuted((self._muted or self._held) and not self._lent))

    def _tellable(self, with_words: bool = False) -> tuple[TaskAsks | TaskEnded | Refused | Arrived, ...]:
        """The news that can go to the talker now. A question goes alone, after the results, and only when no
        other one waits for its answer: beside anything else, nobody could tell what a "yes" is to."""
        results = tuple(news for news in self._news if isinstance(news, TaskEnded | Refused | Arrived))
        return results if results or with_words or self._asked is not None else tuple(self._news[:1])

    def _ask(self, text: str, held: bool) -> _Reply:
        """The whole of what they said, together with what the talker does not know yet."""
        message = [prompts.notes(self._notebook.tell())] if self._recount else []
        message += [prompts.cut(self._cut)] if self._cut is not None else []
        tells = self._tellable(with_words=bool(text))
        changes, self._changes = tuple(self._changes), []
        message += [prompts.changed(line) for line in changes]
        message += [_in_words(news) for news in tells]
        message += [prompts.go(text, again=self._again, at=self._today())] if text else []
        self._replies += 1
        self._answers += 1
        reader = ReplyReader(self._phrases.openers())
        reply = _Reply(self._replies, self._answers, text, held, self._clock(), reader=reader, tells=tells)
        reply.may_allow, reply.recount, reply.cut = self._asked, self._recount, self._cut
        reply.changes = changes
        self._recount, self._again, self._cut = False, bool(text), None
        self._reply = reply
        self._talker.answer(reply.answer, "\n".join(message))
        return reply

    def _speak(self, text: str) -> None:
        """Words that are ours, not the talker's: they only greet and introduce."""
        if not text:
            return
        self._replies += 1
        self._reply = _Reply(self._replies, 0, "", False, self._clock())
        self._read(self._reply, [Piece(text, "happy")])
        self._complete(self._reply)

    def _greet(self) -> None:
        self._greet_at = None
        self._speak(self._phrases.greeting())

    def _say(self, reply: _Reply, index: int) -> None:
        if reply.muffled:
            return
        moods: list[Mood] = [piece.mood for piece in reply.pieces[: index + 1] if piece.mood]
        self._engine.send(
            Say(reply.id, index, reply.pieces[index].text, mood=moods[-1] if moods else "", hold=reply.held)
        )

    def _complete(self, reply: _Reply) -> None:
        """No more pieces will come."""
        reply.written = True
        if reply.muffled:
            return
        if reply.pieces:
            self._engine.send(Say(reply.id, len(reply.pieces), "", last=True, hold=reply.held))
        elif not reply.held:
            self._over(reply)

    def _over(self, reply: _Reply) -> None:
        self._keep_promises(reply)
        self._tell(reply, " ".join(reply.spoken))
        if not reply.asked:  # it had only the news to tell, and did not: it would be the same the next time
            self._told(*reply.tells)
        self._reply = None
        self._again = False
        self._suspected = False
        self._quiet = self._clock()
        self._not_for_us += bool(reply.answer) and len(reply.pieces) <= reply.fillers
        ignored = self._by == "phrase" and self._not_for_us >= NOT_FOR_US and not self._working
        if (reply.goodbye or ignored) and not self._turn:
            self.rest()

    def _tell(self, reply: _Reply, heard: str) -> None:
        """What the person already heard of it says which of its news they know."""
        if all(piece.opens for piece in reply.pieces[reply.fillers : len(reply.spoken)]):
            return
        for news in reply.tells:
            if not _among(news, self._news):
                continue  # known already, or taken back meanwhile: another question of that task may be waiting
            if isinstance(news, TaskEnded | Refused | Arrived):
                self._told(news)
                if self._asked is not None:  # what they answer now may be about the result
                    self._ask_again(self._asked)
            elif reply.asks_within(heard):
                self._told(news)
                self._asked = news

    def _told(self, *told: TaskAsks | TaskEnded | Refused | Arrived) -> None:
        self._news = [news for news in self._news if not _among(news, told)]

    def _keep_promises(self, reply: _Reply) -> None:
        """The person heard it, or there was nothing to hear: what it promised begins now."""
        promises, reply.promises = reply.promises, []
        for promise in promises:
            if not reply.asked:  # it was told what a task wrote, and nobody asked for anything
                log.warning("nobody asked for this: %s", type(promise).__name__)
            elif isinstance(promise, Kept):
                if why := self._keep(promise.text, promise.forget):
                    self._news.append(Refused(why))
            elif isinstance(promise, SettingAsked):
                if why := self._adjust(promise.key, promise.value):
                    self._news.append(Refused(why))
            elif isinstance(promise, TaskAsked):
                self._work += 1
                self._works[self._work] = LiveTask(self._work, promise.request)
                self._tasks.start(self._work, promise.request)
            elif (question := self._questions.get(promise.task)) is None:
                continue  # nothing waits for an answer any more
            elif not promise.allowed or question is reply.may_allow:
                self.decide(promise.task, promise.allowed)
            else:
                log.warning("task %d was allowed before its question was heard", promise.task)
                self._ask_again(question)

    def _ask_again(self, question: TaskAsks) -> None:
        """In the next silence, before any other question."""
        if self._asked is question:
            self._asked = None
        if not _among(question, self._news):
            self._news.insert(0, question)

    def _forget_ask(self, task: int) -> None:
        self._questions.pop(task, None)
        if self._asked is not None and self._asked.task == task:
            self._asked = None
        self._news = [news for news in self._news if news.task != task]

    def _take_back(self, reply: _Reply) -> None:
        """Nobody heard it, and it is not the right answer any more."""
        self._reply = None
        self._stop_talker(reply)
        if not reply.muffled:
            self._engine.send(Hush(reply.id))
        if not reply.held:
            self._before = reply.asked

    def _stop(self, reply: _Reply, heard: str) -> None:
        """The person had begun to hear it."""
        self._reply = None
        self._suspected = False
        self._again = False
        self._quiet = self._clock()
        self._cut = heard
        if not reply.written and self._stop_talker(reply):  # only a word of ours was heard, and it saw nothing
            self._before = reply.asked
        if reply.heard and self._lines and self._lines[-1].who == "assistant":
            self._lines[-1] = replace(self._lines[-1], text=heard, cut=True)

    def _stop_talker(self, reply: _Reply) -> bool:
        """True when it never saw the message: what else was in it goes with the next one."""
        if not self._talker.stop_answering():
            return False
        self._recount |= reply.recount
        self._changes = [*reply.changes, *self._changes]
        self._cut = reply.cut
        return True

    def _silence(self) -> None:
        """Whatever is being said or prepared stops, and nobody waits for it any more."""
        reply = self._reply
        if reply is not None and reply.heard:
            self._engine.send(Hush(reply.id))
            self._stop(reply, " ".join(reply.spoken))
        elif reply is not None:
            self._take_back(reply)
        self._before = ""

    def _add_line(self, who: Literal["person", "assistant"], text: str) -> None:
        self._line += 1
        self._lines.append(LiveLine(self._line, who, text))
        del self._lines[:-KEPT_LINES]

    # --- the view -------------------------------------------------------------------------------

    def _phase(self) -> LivePhase:
        if self._reply is not None and self._reply.heard and not self._turn:
            return "speaking"
        if self._activity == "off":
            return "off"
        if not self._hears:
            return "starting"
        if self._activity == "standby":
            return "asleep"
        if self._turn:
            return "hearing"
        return "attentive" if self._reply is None else "thinking"

    def _show(self) -> None:
        partial, stable = self._partial
        view = LiveView(
            phase=self._phase(),
            started_by=self._by if self.open else "",
            muted=self._muted,
            held=self._held,
            suspected=self._suspected,
            partial=partial,
            stable=stable,
            lines=tuple(self._lines),
            notes=tuple(LiveNote(note.id, note.text, note.before) for note in self._notebook.notes),
            tasks=tuple(self._works.values()),
            mood=self._mood,
            trouble=self._down or self._fault,
        )
        if view != self.view:
            self.view = view
            self._changed(view)


def _join(before: str, text: str) -> str:
    return f"{before} {text}".strip()


def _in_words(news: TaskAsks | TaskEnded | Refused | Arrived) -> str:
    """As the talker gets it."""
    if isinstance(news, Arrived):
        return prompts.answer(news.title, news.text)
    if isinstance(news, Refused):
        return prompts.not_applied(news.why)
    if isinstance(news, TaskAsks):
        return prompts.ask(news.task, news.what, news.exactly)
    return prompts.result(news.task, news.text)


def _letters(text: str) -> int:
    """Without the spaces: some languages do not write them between words."""
    return len("".join(text.split()))


def _among(
    news: TaskAsks | TaskEnded | Refused | Arrived, others: Iterable[TaskAsks | TaskEnded | Refused | Arrived]
) -> bool:
    """That very one: a task may ask the same thing twice."""
    return any(news is other for other in others)


def _same(one: str, other: str) -> bool:
    """The same words, whatever the punctuation."""
    return re.findall(r"\w+", one.casefold()) == re.findall(r"\w+", other.casefold())
