"""The live conversation as one piece: its thread, its processes and what the interface gets.

Nothing runs until the person starts a conversation or wants to be able to call with a phrase. From
then on the engine and the talker stay for a while after the last use, because they take seconds to
begin, and then they end: they are the memory of the feature.

When the person dictates through this engine too, it is always there, with no model but its ears: a
microphone that opens a second after the keys would lose the first words.
"""

from __future__ import annotations

import itertools
import logging
import math
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Final, Literal, Protocol, TypeVar

from app.companion import paths
from app.companion.assistant.instructions import StandingInstructions
from app.companion.assistant.mcp_server import McpServer
from app.companion.assistant.own_session import PopenChild, Spawn, find_cli
from app.companion.assistant.settings_catalog import LIVE_SPECS, live_lines, live_value
from app.companion.contract import AssistantSettings, CompanionSettings, Unsubscribe
from app.companion.dictation import engine_language
from app.companion.live import about, prompts
from app.companion.live.adjust import Adjuster, Apply
from app.companion.live.claude_code import PEER_TOOLS, ClaudeCode
from app.companion.live.contract import (
    Adjusted,
    CallPhrase,
    DictationListener,
    DictationLost,
    DictationNews,
    Echo,
    LiveListener,
    LiveModels,
    LiveSnapshot,
    LiveView,
    NameOf,
    SoundListener,
)
from app.companion.live.conversation import Conversation
from app.companion.live.dictations import Dictations
from app.companion.live.direct import Direct
from app.companion.live.engine_client import EngineClient, EngineProcess, PopenEngine
from app.companion.live.memory import Memory
from app.companion.live.models import Fetch, Machine, ModelShelf, recognition, this_machine
from app.companion.live.persona import Persona
from app.companion.live.phrases import SpokenPhrases, default_name
from app.companion.live.talker import Talker, summarizer
from app.companion.live.tasks import TaskRunner, Worker
from app.companion.live.voices import VOICES, Voice, voice_of
from app.companion.live.wakewords import PhraseBook, PhraseRecorder, RecordingView
from app.companion.runtime import Dispatcher, Task
from app.modelstore.catalog import VOICE_PACKS, PackId
from app.protocol.live import (
    Configure,
    DevicesFound,
    EchoProbe,
    EchoProbeResult,
    Level,
    ListDevices,
    Load,
    Message,
    SpeechEnded,
    SpeechTrack,
    SpokenName,
    Stage,
    Take,
    Woke,
)

log = logging.getLogger(__name__)

TICK_S: Final = 0.1
IDLE_TICK_S: Final = 1.0  # when nobody is there
CLEAN_DB: Final = 12.0  # with this much taken away, what is left of its own voice does not count
KEEP_S: Final = 600.0  # the engine and the talker stay this long after the last use
_STOP_S: Final = 4.0
ENGINE_PROGRAM: Final = "VoiceMateEngine.exe"

# What the engine is needed for. Each one can do what the ones after it do.
_Use = Literal["conversation", "dictation", "ears"]
_L = TypeVar("_L")


class Queue(Protocol):
    """The thread of the service (`Dispatcher`)."""

    def post(self, task: Task) -> None: ...

    def call_later(self, delay_s: float, task: Task) -> object: ...

    def stop(self) -> None: ...

    def join(self, timeout: float) -> None: ...


def engine_command() -> Sequence[str]:
    if getattr(sys, "frozen", False):
        return (str(Path(sys.executable).with_name(ENGINE_PROGRAM)),)
    return (sys.executable, "-X", "utf8", "-m", "app.light")


def notes_folder(settings: AssistantSettings) -> str:
    """The folder of notes the person chose, when it is there."""
    folder = settings.obsidian_vault.strip()
    return folder if folder and Path(folder).is_dir() else ""


def writing_in(folder: str) -> tuple[str, ...]:
    """What a task may change without asking: asking for a note is already the permission for it."""
    if not folder:
        return ()
    whole = Path(folder).resolve().as_posix()
    if len(whole) > 1 and whole[1] == ":":  # a Windows path, the way permission rules take it
        whole = f"/{whole[0].lower()}{whole[2:]}"
    return (f"Edit(/{whole}/**)",)


def what_they_want(settings: AssistantSettings) -> str:
    """What the person wants of every conversation: the same texts the assistant follows."""
    wishes = [f"Call them {settings.user_name}."] if settings.user_name else []
    wishes += [f"- {item.text}" for item in StandingInstructions(paths.assistant_instructions_path()).items()]
    return "\n".join(wishes)


class LiveServiceImpl:
    def __init__(
        self,
        settings: Callable[[], CompanionSettings],
        interface_language: Callable[[], str],
        *,
        servers: Callable[[], Mapping[str, McpServer]] = dict,
        apply: Apply | None = None,
        claude: ClaudeCode | None = None,
        instructions: Path | None = None,
        wishes: Callable[[AssistantSettings], str] = what_they_want,
        folder: Path | None = None,
        models_dir: Path | None = None,
        phrases_path: Path | None = None,
        memory_path: Path | None = None,
        log_file: Path | None = None,
        machine: Machine | None = None,
        queue: Queue | None = None,
        clock: Callable[[], float] = time.perf_counter,
        today: Callable[[], datetime] = datetime.now,
        command: Callable[[], Sequence[str]] = engine_command,
        spawn_engine: Callable[[Sequence[str], Path], EngineProcess] = PopenEngine,
        spawn_child: Spawn = PopenChild,
        find_cli: Callable[[Mapping[str, str]], str | None] = find_cli,
        fetch: Fetch | None = None,
    ) -> None:
        """`servers` are the tools of VoiceMate that a task may use."""
        self._settings = settings
        self._interface_language = interface_language
        self._servers = servers
        self._wishes_of = wishes
        self._folder = folder or paths.live_dir()
        self._models_dir = models_dir or paths.models_dir()
        self._machine = machine or this_machine()
        self._queue = queue or Dispatcher("live")
        self._clock = clock
        self._today = today
        self._lock = threading.Lock()  # what is published, and the listeners
        self._snapshot = LiveSnapshot()
        self._listeners: list[LiveListener] = []
        self._sound_listeners: list[SoundListener] = []
        self._dictation_listeners: list[DictationListener] = []
        self._numbers = itertools.count(1)  # of the dictations
        self._calls = 0
        self._was_open = False
        self._devices = DevicesFound()
        self._echo: Echo = ""
        self._stage = Stage("starting")  # of the engine
        self._trying = False  # the interface shows the level of the microphone
        self._words = ""  # of the interface, waiting for the voice
        self._next_tick = math.inf
        self._used: dict[_Use, float] = {}  # when the engine was last needed for it
        self._loaded: tuple[str, str] | None = None  # the packs it was asked to load; None: it does not run
        self._talker_used = clock()
        self._brief: tuple[str, ...] = ()
        self._renew = False  # the talker starts again once it said what it is saying
        self._seen: dict[str, str] = {}  # the settings it may change, as the talker knows them
        self._adjusted: Adjusted | None = None
        self._adjuster = Adjuster(settings, apply, self._tell_adjusted)

        post = self._queue.post
        self._claude = claude or ClaudeCode(
            settings, lambda title, text: post(lambda: self._conversation.heard_from(title, text))
        )
        self._rules = instructions or paths.assistant_instructions_path()
        self._memory = Memory(memory_path or paths.live_memory_path())
        self._started = today().isoformat()  # what this conversation is remembered by
        self._forgotten = False  # they asked for it: it is not kept again
        self._book = PhraseBook(phrases_path or paths.live_phrases_path())
        self._shelf = ModelShelf(self._models_dir, post, self._models_changed, fetch=fetch)
        self._engine = EngineClient(
            command,
            self._engine_settings,
            self._engine_event,
            post,
            self._queue.call_later,
            clock,
            log_file or paths.light_engine_log_path(),
            spawn=spawn_engine,
        )
        self._talker = Talker(
            lambda line: post(lambda: self._talker.read(line)),
            lambda event: post(lambda: self._conversation.talker_event(event)),
            self._folder,
            clock,
            self._talker_brief,
            lambda: self._settings().live.model,
            spawn=spawn_child,
            find=find_cli,
        )
        self._tasks = TaskRunner(
            lambda line: post(lambda: self._tasks.read(line)),
            lambda news: post(lambda: self._conversation.task_event(news)),
            self._folder,
            self._worker,
            spawn=spawn_child,
            find=find_cli,
        )
        self._persona = Persona(
            self._folder / "persona.json", summarizer(self._folder, spawn=spawn_child, find=find_cli)
        )
        self._phrases = SpokenPhrases(self._language, self._name)
        self._conversation = Conversation(
            self._engine,
            self._talker,
            self._tasks,
            self._phrases,
            clock,
            self._view_changed,
            today,
            adjust=self._adjuster.ask,
            keep=self._keep,
            route=lambda text: self._direct.take(text),
        )
        self._direct = Direct(self._claude, self._language, self._name)
        self._recorder = PhraseRecorder(self._engine.send, self._recording_changed)
        self._dictations = Dictations(self._engine.send, clock, self._tell_dictation, self._publish)
        self._snapshot = LiveSnapshot(name=self._name())

    # --- from any thread ------------------------------------------------------------------------

    def start(self) -> None:
        self._do(self._apply)

    def stop(self) -> None:
        ended = threading.Event()

        def close() -> None:
            self._remember()
            self._talker.close()
            self._tasks.close()
            self._claude.close()
            self._shelf.cancel()
            self._engine.stop()
            ended.set()

        self._queue.post(close)
        ended.wait(_STOP_S)
        self._queue.stop()
        self._queue.join(1.0)

    def snapshot(self) -> LiveSnapshot:
        with self._lock:
            return self._snapshot

    def subscribe(self, listener: LiveListener) -> Unsubscribe:
        with self._lock:
            self._listeners.append(listener)
            snapshot = self._snapshot
        listener(snapshot)
        return lambda: self._forget(self._listeners, listener)

    def subscribe_sound(self, listener: SoundListener) -> Unsubscribe:
        with self._lock:
            self._sound_listeners.append(listener)
        return lambda: self._forget(self._sound_listeners, listener)

    def subscribe_dictation(self, listener: DictationListener) -> Unsubscribe:
        with self._lock:
            self._dictation_listeners.append(listener)
        return lambda: self._forget(self._dictation_listeners, listener)

    def apply_settings(self) -> None:
        self._do(self._apply)

    def undo_change(self) -> None:
        self._do(self._undo)

    def talk(self) -> None:
        self._do(self._talk)

    def rest(self) -> None:
        self._do(self._conversation.rest)

    def hush(self) -> None:
        self._do(self._conversation.hush)

    def mute(self, muted: bool) -> None:
        self._do(lambda: self._conversation.mute(muted))

    def hold(self, held: bool) -> None:
        self._do(lambda: self._conversation.hold(held))

    def write(self, text: str) -> None:
        self._do(lambda: self._write(text))

    def clear(self) -> None:
        self._do(self._clear)

    def remove_note(self, note: int) -> None:
        self._do(lambda: self._conversation.remove_note(note))

    def decide(self, task: int, allowed: bool) -> None:
        self._do(lambda: self._conversation.decide(task, allowed))

    def cancel_task(self, task: int) -> None:
        self._do(lambda: self._conversation.cancel_task(task))

    def dictate(self) -> int:
        number = next(self._numbers)
        self._do(lambda: self._dictate(number))
        return number

    def finish_dictation(self, dictation: int) -> None:
        self._do(lambda: self._dictations.finish(dictation))

    def cancel_dictation(self, dictation: int) -> None:
        self._do(lambda: self._dictations.cancel(dictation))

    def install_models(self) -> None:
        self._do(self._shelf.install)

    def cancel_install(self) -> None:
        self._do(self._shelf.cancel)

    def find_devices(self) -> None:
        self._do(self._find_devices)

    def try_microphone(self, on: bool) -> None:
        self._do(lambda: self._try_microphone(on))

    def try_voice(self, whose: NameOf = "companion") -> None:
        self._do(lambda: self._try_voice(whose))

    def say(self, text: str) -> None:
        self._do(lambda: self._say(text))

    def record_phrase(self) -> None:
        self._do(self._record)

    def next_take(self) -> None:
        self._do(self._next_take)

    def save_phrase(self, name: str) -> None:
        self._do(lambda: self._save_phrase(name))

    def cancel_recording(self) -> None:
        self._do(self._cancel_recording)

    def rename_phrase(self, phrase: str, name: str) -> None:
        self._do(lambda: self._change_phrases(lambda: self._book.rename(phrase, name)))

    def remove_phrase(self, phrase: str) -> None:
        self._do(lambda: self._change_phrases(lambda: self._book.remove(phrase)))

    # --- the conversation -----------------------------------------------------------------------

    def _talk(self) -> None:
        if self._conversation.open:
            self._conversation.rest()
        elif self._can_start():
            self._conversation.start()

    def _write(self, text: str) -> None:
        if self._can_start():
            self._conversation.write(text)

    def _can_start(self) -> bool:
        """Without the models the companion only appears, to say what is missing."""
        self._cancel_recording()
        self._trying = False
        self._shelf.want(self._packs())
        if self._shelf.view.missing:
            self._calls += 1
            self._publish()
            return False
        self._use("conversation")
        return True

    def _remember(self) -> None:
        view = self._conversation.view
        spoke = any(line.who == "person" for line in view.lines)
        if spoke and not self._forgotten and self._settings().live.memory:
            notes = [note.text for note in view.notes]
            self._memory.keep(self._started, notes, self._conversation.said(self._name()))

    def _clear(self) -> None:
        self._memory.drop(self._started)  # a new subject: nothing of this one is kept
        self._started, self._forgotten = self._today().isoformat(), False
        self._direct.leave()
        self._conversation.clear()
        self._talker.close()
        if self._conversation.open:
            self._talker.wake()

    def _view_changed(self, _view: LiveView) -> None:
        before, self._was_open = self._was_open, self._conversation.open
        if before and not self._was_open:
            self._remember()
        self._calls += self._was_open and not before
        self._publish()

    # --- the dictation --------------------------------------------------------------------------

    def _dictate(self, number: int) -> None:
        self._shelf.want(self._packs())
        if {"core", self._dictation_pack()} & set(self._shelf.view.missing):
            self._calls += 1
            self._publish()
            self._tell_dictation(DictationLost(number, "models"))
            return
        self._use("dictation")
        self._dictations.begin(number)
        if self._engine.running:
            self._provide()
        else:  # it cannot even start
            self._dictations.engine_died()

    def _tell_dictation(self, news: DictationNews) -> None:
        with self._lock:
            listeners = list(self._dictation_listeners)
        for listener in listeners:
            listener(news)

    # --- what it needs --------------------------------------------------------------------------

    def _use(self, what: _Use) -> None:
        """The engine is needed now, and stays for a while."""
        self._used[what] = self._clock()
        before, was_running = self._loaded, self._engine.running
        self._provide()
        self._engine.start()  # it may have given up
        if was_running and before == self._loaded and self._stage.stage == "failed":
            self._engine.configure()  # a model that did not load may load now

    def _provide(self) -> None:
        """Only what is used, or was until a short while ago, is in memory."""
        before, self._loaded = self._loaded, self._needed()
        if self._loaded == before:
            return
        if self._loaded is None:
            self._engine.stop()
            self._stage = Stage("starting")
        elif before is None:
            self._engine.start()
        else:
            self._engine.configure()

    def _needed(self) -> tuple[str, str] | None:
        """The recognizer and the voice."""
        now = self._clock()
        if self._conversation.view.phase != "off" or self._recorder.open or self._words:
            self._used["conversation"] = now
        if self._dictations.open:
            self._used["dictation"] = now
        if self._trying:
            self._used["ears"] = now
        lately = {what for what, at in self._used.items() if now - at < KEEP_S}
        if "conversation" in lately:
            speech = self._dictation_pack() if self._dictations.open else self._speech_pack()
            return speech, self._voice().pack
        if "dictation" in lately:
            return self._dictation_pack(), ""
        return ("", "") if "ears" in lately or self._waits_for_the_keys() else None

    def _waits_for_the_keys(self) -> bool:
        return self._settings().engine_mode == "light" and "core" not in self._shelf.view.missing

    def _find_devices(self) -> None:
        self._use("ears")
        self._engine.send(ListDevices())

    def _try_microphone(self, on: bool) -> None:
        self._trying = on
        if on:
            self._use("ears")
        self._conversation.lend_microphone(on or self._recorder.open)

    def _try_voice(self, whose: NameOf) -> None:
        person = self._settings().assistant.user_name if whose == "person" else ""
        self._say(self._phrases.hello(person) if person else self._phrases.sample())

    def _say(self, text: str) -> None:
        self._words = text
        self._use("conversation")
        self._speak()

    def _speak(self) -> None:
        if self._words and self._stage.able("speak"):
            words, self._words = self._words, ""
            self._engine.send(EchoProbe())
            self._conversation.say(words)

    # --- the phrases ----------------------------------------------------------------------------

    def _record(self) -> None:
        self._conversation.lend_microphone(True)
        self._use("conversation")
        self._recorder.prepare()
        self._next_take()

    def _next_take(self) -> None:
        if self._recorder.open and self._stage.able("hear"):
            self._recorder.listen()

    def _save_phrase(self, name: str) -> None:
        if self._recorder.save(name, self._book.add):
            self._conversation.lend_microphone(self._trying)
            self._apply()

    def _cancel_recording(self) -> None:
        if self._recorder.open:
            self._recorder.cancel()
            self._conversation.lend_microphone(self._trying)

    def _change_phrases(self, change: Task) -> None:
        change()
        self._apply()

    # --- the settings ---------------------------------------------------------------------------

    def _apply(self) -> None:
        live = self._settings().live
        waits = live.wait_for_phrase and bool(self._book.phrases)
        self._shelf.want(self._packs())
        self._conversation.wait_for_phrase(waits and (self._engine.running or not self._shelf.view.missing))
        before = self._loaded
        self._provide()
        if before is not None and before == self._loaded:
            self._engine.configure()
        brief = (self._name(), self._language(), live.model)
        values = {item.key: live_value(item, self._settings()) for item in LIVE_SPECS}
        if self._seen and self._talker.running:
            changed = [f"{key} = {value}" for key, value in values.items() if self._seen.get(key) != value]
            self._conversation.settings_changed(changed)
        self._seen = values
        if self._talker.running and brief != self._brief:  # who it is has changed
            if live == self._adjuster.applied and self._conversation.answering:
                self._renew = True  # it asked for this itself: it finishes what it is saying
            else:
                self._renew = False
                self._conversation.hush()
                self._talker.close()
        self._publish()

    def _keep(self, text: str, forget: bool) -> str:
        """Keeps or drops a rule. Returns why it could not, or nothing."""
        if forget and text.strip().casefold() == "conversations":
            self._memory.forget()
            self._forgotten = True
            self._publish()
            return ""
        rules = StandingInstructions(self._rules)  # as they are now: the assistant may keep some too
        if forget:
            result = rules.forget(text)
            problem = {"missing": "there is no rule like that", "ambiguous": "more than one rule is like that"}
            why = problem.get(result, "")
        else:
            why = "" if rules.add(text) else "that rule is kept already"
        self._publish()
        return why

    def _undo(self) -> None:
        self._adjuster.undo()  # nothing to say when there is nothing to undo

    def _tell_adjusted(self, adjusted: Adjusted) -> None:
        self._adjusted = adjusted
        self._publish()

    def _engine_settings(self) -> Configure:
        settings = self._settings()
        live, person, voice = settings.live, settings.assistant.user_name, self._voice()
        speech_pack, voice_pack = self._loaded or ("", "")
        return Configure(
            models_dir=str(self._models_dir),
            stt_pack=speech_pack,
            voice_pack=voice_pack,
            language=self._language(),
            voice=voice.speaker,
            voice_speed=live.voice_speed * voice.speed,
            voice_size=live.voice_size,
            names=(SpokenName(self._name(), live.name_said), SpokenName(person, live.person_said)),
            ready=self._phrases.ready(),
            volume=live.volume,
            input_device=live.input_device,
            output_device=live.output_device,
            patience=live.patience,
            interruptions=live.interruptions,
            remove_echo=live.remove_echo,
            wake_phrases=self._book.phrases,
            wake_sensitivity=live.wake_sensitivity,
        )

    def _packs(self) -> tuple[PackId, ...]:
        """In the order they are downloaded: with the first two, that are small, it already speaks."""
        packs: tuple[PackId, ...] = ("core", self._voice().pack, self._speech_pack())
        if self._settings().engine_mode == "light" and self._dictation_pack() not in packs:
            packs += (self._dictation_pack(),)
        return packs

    def _voice(self) -> Voice:
        return VOICES[voice_of(self._settings().live.voice, self._language())]

    def _speech_pack(self) -> PackId:
        return recognition(self._settings().live.speech, self._language(), self._machine)

    def _dictation_pack(self) -> PackId:
        """It may be in another language than the conversation."""
        settings = self._settings()
        language = engine_language(settings).transcription
        if language == "auto":
            language = self._interface_language()[:2].lower()
        return recognition(settings.live.speech, language, self._machine)

    def _language(self) -> str:
        chosen = self._settings().live.language
        return (self._interface_language() if chosen == "interface" else chosen)[:2].lower()

    def _name(self) -> str:
        return self._settings().live.name or default_name(self._language())

    def _talker_brief(self) -> str:
        settings, name, language = self._settings(), self._name(), self._language()
        self._brief = (name, language, settings.live.model)
        wishes, so_far = self._wishes_of(settings.assistant), self._conversation.so_far()
        first, today = self._phrases.openers(), self._today()
        self._seen = {item.key: live_value(item, settings) for item in LIVE_SPECS}
        return prompts.system_prompt(
            name,
            language,
            openers=first,
            wishes=wishes,
            persona=self._persona.text(settings.assistant),
            notes=bool(notes_folder(settings.assistant)),
            so_far=so_far,
            remembered=self._memory.told(but=self._started) if settings.live.memory else "",
            today=today,
            settings=live_lines(settings),
            about=about.card(settings, name),
        )

    def _worker(self) -> Worker:
        settings, name, language = self._settings(), self._name(), self._language()
        wishes, said = self._wishes_of(settings.assistant), self._conversation.said(name)
        manual = about.manual_folder()
        claude = self._claude.on
        notes = notes_folder(settings.assistant)
        folders = tuple(folder for folder in (str(manual or ""), notes) if folder)
        return Worker(
            prompts.worker_brief(
                name, language, wishes=wishes, said=said, manual=str(manual or ""), claude_code=claude, notes=notes
            ),
            tools=(*(PEER_TOOLS if claude else ()), *writing_in(notes)),
            folders=folders,
            model=settings.live.task_model,
            permission=settings.assistant.permission_mode,
            servers={**self._servers(), **self._claude.servers()},
        )

    # --- on its thread --------------------------------------------------------------------------

    def _do(self, task: Task) -> None:
        def run() -> None:
            task()
            self._keep_ticking()

        self._queue.post(run)

    def _engine_event(self, event: Message) -> None:
        match event:
            case Level() | SpeechTrack() | SpeechEnded():
                for listener in list(self._sound_listeners):
                    listener(event)
            case Take():
                self._recorder.take(event)
            case DevicesFound():
                self._devices = event
                self._publish()
            case Woke() if self._stage.stage != "ready" and not (self._trying or self._recorder.open):
                self._calls += 1  # it cannot talk yet, but it comes
                self._publish()
            case EchoProbeResult():
                self._echo = "none" if not event.heard else "removed" if event.removed_db >= CLEAN_DB else "left"
                self._publish()
            case Load():
                log.debug("the light engine: %.0f%% of a core, %d MB", event.cpu_percent, event.memory_mb)
        self._conversation.engine_event(event)
        self._dictations.engine_event(event)
        if isinstance(event, Stage):
            self._staged(event)
        self._keep_ticking()  # it may have come back by itself

    def _staged(self, stage: Stage) -> None:
        before, self._stage = self._stage, stage
        hears = stage.able("hear") and not before.able("hear")
        if hears and self._recorder.view.phase in ("opening", "listening"):  # it may have died in the middle
            self._recorder.listen()
        if stage.able("speak"):
            self._speak()
        elif stage.stage == "failed" or not VOICE_PACKS.isdisjoint(stage.packs):
            self._words = ""  # not much later, out of the blue
        if stage.stage in ("missing", "failed"):
            self._shelf.want(self._packs())
        if not self._engine.running:
            self._dictations.engine_died()

    def _models_changed(self, models: LiveModels) -> None:
        arrived = set(self._snapshot.models.missing) - set(models.missing)
        self._publish()
        if arrived:
            self._apply()

    def _recording_changed(self, _view: RecordingView) -> None:
        self._publish()

    def _keep_ticking(self) -> None:
        busy = self._talker.running or self._tasks.running or self._dictations.open
        if not busy and not self._engine.running:
            return
        wait = TICK_S if busy or self._conversation.view.phase != "off" else IDLE_TICK_S
        at = self._clock() + wait
        if at < self._next_tick:
            self._next_tick = at
            self._queue.call_later(wait, lambda: self._tick(at))

    def _tick(self, at: float) -> None:
        if at != self._next_tick:  # another one was needed sooner
            return
        self._next_tick = math.inf
        self._conversation.tick()
        self._talker.tick()
        if self._renew and not self._conversation.answering:  # it has finished saying it
            self._renew = False
            self._talker.close()
        self._dictations.tick()
        now = self._clock()
        if self._conversation.open:
            self._talker_used = now
        elif self._talker.running and now - self._talker_used > KEEP_S:
            self._talker.close()
        self._provide()
        self._keep_ticking()

    def _publish(self) -> None:
        snapshot = LiveSnapshot(
            name=f"{self._name()} → {self._direct.title}" if self._direct.title else self._name(),
            view=self._conversation.view,
            models=self._shelf.view,
            phrases=tuple(CallPhrase(phrase.id, phrase.name) for phrase in self._book.phrases),
            recording=self._recorder.view,
            devices=self._devices,
            echo=self._echo,
            dictation=self._dictations.view,
            calls=self._calls,
            adjusted=self._adjusted,
        )
        with self._lock:
            if snapshot == self._snapshot:
                return
            self._snapshot = snapshot
            listeners = list(self._listeners)
        for listener in listeners:
            listener(snapshot)

    def _forget(self, listeners: list[_L], listener: _L) -> None:
        with self._lock:
            if listener in listeners:
                listeners.remove(listener)
