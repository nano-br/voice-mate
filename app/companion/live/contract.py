"""What the interface sees of a live conversation, and what it can ask for.

`LiveView` changes a few times per second at most. What moves with the sound (levels, the mouth,
the word being spoken) does not go through it: the interface gets `Level` and `SpeechTrack` as they
come from the engine (app/protocol/live.py) and follows the clock by itself.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol

from app.companion.contract import Unsubscribe
from app.companion.live.talker import TalkerTrouble
from app.companion.live.wakewords import RecordingView
from app.modelstore.catalog import VOICE_PACKS, PackId
from app.modelstore.downloader import DownloadErrorCode, Progress
from app.protocol.live import (
    DevicesFound,
    DictationEnded,
    DictationOpened,
    FaultCode,
    Level,
    Mood,
    SpeechEnded,
    SpeechTrack,
)

LivePhase = Literal[
    "off",  # the microphone is closed
    "starting",  # opening it, or loading the models
    "asleep",  # waits for the phrase of the person
    "attentive",  # in conversation, nobody is speaking
    "hearing",
    "thinking",
    "speaking",
]
# How the conversation began: it decides how long the silence may last.
StartedBy = Literal["phrase", "person"]
NameOf = Literal["companion", "person"]
LiveTrouble = FaultCode | TalkerTrouble
TaskState = Literal["working", "done", "failed", "cancelled"]
# What a task is doing now, for the interface to translate.
TaskStep = Literal["waiting", "thinking", "reading", "searching", "browsing", "running", "writing"]
DictationPhase = Literal["off", "opening", "listening", "writing"]
# Why there is nothing of a dictation, when it was not that nobody spoke.
LostBecause = Literal["microphone", "models", "engine"]


@dataclass(frozen=True)
class LiveLine:
    """Something that was said. `cut`: it was interrupted, `text` is what was heard."""

    id: int
    who: Literal["person", "assistant"]
    text: str
    cut: bool = False


@dataclass(frozen=True)
class LiveNote:
    id: int
    text: str
    before: str = ""  # what it said until the person corrected it


@dataclass(frozen=True)
class LiveAsk:
    """Something a task will only do if the person says so, by voice or in the window."""

    what: str  # in the words of the task
    exactly: str  # the command, the file, the address


@dataclass(frozen=True)
class LiveTask:
    id: int
    request: str
    state: TaskState = "working"
    step: TaskStep = "thinking"
    detail: str = ""  # what it reads, looks for or runs
    ask: LiveAsk | None = None  # it waits for the person's word
    result: str = ""


@dataclass(frozen=True)
class LiveView:
    phase: LivePhase = "off"
    started_by: StartedBy | Literal[""] = "person"  # "" = nobody: it only speaks for the interface
    muted: bool = False
    held: bool = False  # the person is dictating into another window: it does not listen meanwhile
    suspected: bool = False  # someone may be interrupting: the reply was lowered
    partial: str = ""  # what the person is saying now
    stable: int = 0  # characters of `partial` that will not change
    lines: tuple[LiveLine, ...] = ()
    notes: tuple[LiveNote, ...] = ()
    tasks: tuple[LiveTask, ...] = ()
    mood: Mood = ""
    trouble: LiveTrouble | Literal[""] = ""

    @property
    def open(self) -> bool:
        """There is a conversation."""
        return self.started_by != "" and self.phase not in ("off", "asleep")


class LivePhrases(Protocol):
    """What the assistant says without asking the model, in the person's language."""

    def greeting(self) -> str: ...

    def filler(self) -> str: ...

    def openers(self) -> tuple[str, ...]:
        """The first words of an answer whose sound is ready."""
        ...

    def trouble(self, trouble: LiveTrouble) -> str: ...


@dataclass(frozen=True)
class LiveModels:
    """The packs of app/modelstore that the settings ask for on this machine."""

    packs: tuple[PackId, ...] = ()
    missing: tuple[PackId, ...] = ()  # nothing works until they are here
    download_bytes: int = 0  # of the missing ones
    progress: Progress | None = None  # they are being downloaded
    trouble: DownloadErrorCode | Literal[""] = ""  # why the last download stopped

    @property
    def speaks(self) -> bool:
        """The voice is here, whatever else is still missing."""
        return any(pack in VOICE_PACKS and pack not in self.missing for pack in self.packs)


# What the last trial of the voice told about this room: the microphone does not hear the loudspeaker,
# it does and that is taken away, or part of it stays ("" = not tried yet).
Echo = Literal["", "none", "removed", "left"]


@dataclass(frozen=True)
class CallPhrase:
    """A phrase that calls the companion."""

    id: str
    name: str


@dataclass(frozen=True)
class DictationView:
    """What the person is dictating into another window."""

    phase: DictationPhase = "off"
    text: str = ""  # as far as it was understood
    stable: int = 0  # characters of `text` that will not change


@dataclass(frozen=True)
class DictationLost:
    """It did not reach its end."""

    dictation: int
    why: LostBecause
    detail: str = ""  # English, for the log
    text: str = ""  # what had been understood of it


@dataclass(frozen=True)
class Adjusted:
    """What the companion just changed of itself, for the window to say and offer to undo."""

    number: int  # grows with every change
    key: str
    value: str
    undone: bool = False


@dataclass(frozen=True)
class LiveSnapshot:
    name: str = ""  # of the companion
    view: LiveView = LiveView()
    models: LiveModels = LiveModels()
    phrases: tuple[CallPhrase, ...] = ()
    recording: RecordingView = RecordingView()
    devices: DevicesFound = DevicesFound()
    echo: Echo = ""
    dictation: DictationView = DictationView()
    calls: int = 0  # one more whenever the companion should appear on screen
    adjusted: Adjusted | None = None  # the last setting it changed of itself


LiveListener = Callable[[LiveSnapshot], None]
# What moves with the sound, as it comes from the engine.
LiveSound = Level | SpeechTrack | SpeechEnded
SoundListener = Callable[[LiveSound], None]
DictationNews = DictationOpened | DictationEnded | DictationLost
DictationListener = Callable[[DictationNews], None]


class LiveService(Protocol):
    """Every method but `stop` returns at once and may be called from any thread."""

    def start(self) -> None:
        """At startup: waits for the phrase when the person wants that."""

    def stop(self) -> None:
        """BLOCKING (a few seconds at most): everything ends. Used at quit."""

    def snapshot(self) -> LiveSnapshot: ...

    def subscribe(self, listener: LiveListener) -> Unsubscribe:
        """Delivers the current snapshot at once, then every change (on the service's thread)."""

    def subscribe_sound(self, listener: SoundListener) -> Unsubscribe: ...

    def apply_settings(self) -> None:
        """Something in the settings changed."""

    # the conversation

    def undo_change(self) -> None:
        """Puts back the last setting the companion changed."""

    def talk(self) -> None:
        """Begins a conversation, or ends the one that is open."""

    def rest(self) -> None: ...

    def hush(self) -> None: ...

    def mute(self, muted: bool) -> None: ...

    def hold(self, held: bool) -> None:
        """The microphone belongs to a dictation until it ends."""

    def write(self, text: str) -> None: ...

    def clear(self) -> None:
        """A new subject: nothing of the conversation is kept."""

    def remove_note(self, note: int) -> None: ...

    def decide(self, task: int, allowed: bool) -> None: ...

    def cancel_task(self, task: int) -> None: ...

    # what is said between two presses of the keys becomes a text

    def dictate(self) -> int:
        """Listens until it is finished or cancelled. The number names this dictation: when it is not
        cancelled, one `DictationEnded` or one `DictationLost` comes for it, whatever happens."""

    def finish_dictation(self, dictation: int) -> None: ...

    def cancel_dictation(self, dictation: int) -> None: ...

    def subscribe_dictation(self, listener: DictationListener) -> Unsubscribe:
        """On the service's thread."""

    # what it needs

    def install_models(self) -> None: ...

    def cancel_install(self) -> None: ...

    def find_devices(self) -> None: ...

    def try_microphone(self, on: bool) -> None:
        """Opens it only to show that it hears the person."""

    def try_voice(self, whose: NameOf = "companion") -> None:
        """Says a sentence with the voice of the settings."""

    def say(self, text: str) -> None:
        """Out of a conversation, as soon as the voice is there. With the microphone open it also
        tells how much of it comes back (`LiveSnapshot.echo`)."""

    # the phrases that call it

    def record_phrase(self) -> None: ...

    def next_take(self) -> None: ...

    def save_phrase(self, name: str) -> None: ...

    def cancel_recording(self) -> None: ...

    def rename_phrase(self, phrase: str, name: str) -> None: ...

    def remove_phrase(self, phrase: str) -> None: ...
