"""Messages between the companion and the light engine: one JSON object per line.

The companion writes commands to the engine's stdin and reads events from its stdout. Both sides
are the same version of VoiceMate, so there is no negotiation; an unknown message or field is
ignored, which keeps a half updated installation from crashing. The end of stdin ends the engine.

Every message is a frozen dataclass registered under a short name ("t" in the JSON). Times are
seconds of `time.perf_counter()`, which both processes read from the same system counter: the
companion uses them to move the mouth and the captions with the sample that is playing.

Standard library only: the companion imports it (tests/test_import_boundary.py).
"""

from __future__ import annotations

import dataclasses
import json
import types
import typing
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final, Literal, TypeVar, Union, get_args, get_origin, get_type_hints

# What the engine does with the microphone: nothing (closed), wait for the wake phrase, or converse.
EngineActivity = Literal["off", "standby", "live"]
# Open a dictation, write down what is still in the air and end it, or forget it.
DictationStep = Literal["start", "finish", "cancel"]
# How long the engine waits before it decides that the person finished.
Patience = Literal["quick", "balanced", "patient"]
# "loading": models are being read. "missing": a pack has to be downloaded first. "resting": all it
# was asked to load is there, but it was not asked for everything.
EngineStage = Literal["starting", "loading", "resting", "ready", "missing", "failed"]
# What it can already do while other models are being loaded or downloaded.
EngineAbility = Literal["hear", "speak", "understand"]
# Why the engine cannot do something, in a form the companion can translate.
FaultCode = Literal[
    "microphone_missing",
    "microphone_denied",
    "microphone_failed",
    "speaker_failed",
    "model_missing",
    "model_broken",
    "recognition_failed",
    "voice_failed",
    "internal",
]
# What a recorded take of the wake phrase was worth.
TakeVerdict = Literal["good", "too_short", "too_long", "too_quiet", "too_different", "nothing_heard"]
# What a piece of a reply is said with, in the voice and in the face. "": nothing in particular.
Mood = Literal["", "happy", "curious", "surprised", "sorry", "proud", "calm"]
# Why playback ended.
SpeechEnd = Literal["finished", "interrupted", "cancelled"]

MOUTH_CHANNELS: Final = 6  # open, wide, round, tongue, teeth, press
MOUTH_RATE: Final = 50  # mouth frames per second in `SpeechTrack.mouth`


class Message:
    """Base of every command and event."""


_REGISTRY: dict[str, type[Message]] = {}
_NAMES: dict[type[Message], str] = {}
_M = TypeVar("_M", bound=type[Message])


def _message(name: str) -> Callable[[_M], _M]:
    def register(cls: _M) -> _M:
        _REGISTRY[name] = cls
        _NAMES[cls] = name
        return cls

    return register


# --- commands: companion -> engine -------------------------------------------------------------


@dataclass(frozen=True)
class WakePhrase:
    """A phrase the person recorded: `takes` are base64 of float32 embeddings (frames x 96)."""

    id: str
    name: str
    takes: tuple[str, ...] = ()
    heard: tuple[str, ...] = ()  # what recognition understood in each take: it confirms a match
    threshold: float = 0.0  # 0 = the engine's own


@dataclass(frozen=True)
class SpokenName:
    """The name of somebody in the conversation, and how it sounds when the voice would get it wrong."""

    written: str
    said: str = ""  # "" = the engine's own idea of it


@dataclass(frozen=True)
class ShortSaying:
    """A few words that are said often, in the mood they are usually said in."""

    text: str
    mood: Mood = ""


@_message("configure")
@dataclass(frozen=True)
class Configure(Message):
    """Everything the engine needs. Sent first, and again whenever a setting changes: the engine
    reloads only what is different."""

    models_dir: str
    stt_pack: str  # ids of app.modelstore.catalog; "" = not needed now, its memory is freed
    voice_pack: str
    language: str = "pt"  # of the conversation: "pt", "en", "es", "ru", "zh"...
    voice: int = 1  # speaker of the voice pack
    voice_speed: float = 1.0
    voice_size: float = 1.0  # above 1 the voice is smaller and higher, like a small creature's
    names: tuple[SpokenName, ...] = ()
    ready: tuple[ShortSaying, ...] = ()  # their sound is made in advance, to be heard as soon as it is asked for
    volume: float = 1.0
    input_device: str = ""  # a device name; "" = the system's default
    output_device: str = ""
    patience: Patience = "balanced"
    interruptions: bool = True  # speaking over the assistant stops it
    remove_echo: bool = True
    threads: int = 0  # 0 = decided from the processor
    wake_phrases: tuple[WakePhrase, ...] = ()
    wake_sensitivity: float = 0.5  # 0 strict .. 1 loose


@_message("activity")
@dataclass(frozen=True)
class SetActivity(Message):
    activity: EngineActivity


@_message("mute")
@dataclass(frozen=True)
class SetMuted(Message):
    """The microphone stays open but nothing is heard (the reply may still be playing)."""

    muted: bool


@_message("dictate")
@dataclass(frozen=True)
class Dictate(Message):
    """Everything that is said from "start" to "finish" becomes one text, however long the pauses.
    Meanwhile neither the conversation nor the wake phrase hears anything."""

    dictation: int
    step: DictationStep


@_message("say")
@dataclass(frozen=True)
class Say(Message):
    """One piece of a reply, in order. Playback of the reply starts with its first piece unless
    `hold` is set: then it waits for `Release` (speculative replies)."""

    reply: int
    piece: int
    text: str
    language: str = ""  # "" = the conversation's
    mood: Mood = ""
    last: bool = False
    hold: bool = False


@_message("release")
@dataclass(frozen=True)
class Release(Message):
    reply: int


@_message("hush")
@dataclass(frozen=True)
class Hush(Message):
    """Stop a reply (0 = any) and forget what was queued for it."""

    reply: int = 0


@_message("enroll")
@dataclass(frozen=True)
class Enroll(Message):
    """Record takes of a wake phrase: "start" listens for the next take, "cancel" leaves."""

    action: Literal["start", "cancel"]
    phrase: str = ""  # id of the phrase being recorded
    takes: tuple[str, ...] = ()  # those already accepted, to compare the next one with


@_message("probe")
@dataclass(frozen=True)
class EchoProbe(Message):
    """Measure, during the next reply, how much of it the microphone hears and how much is removed."""


@_message("devices")
@dataclass(frozen=True)
class ListDevices(Message):
    pass


@_message("shutdown")
@dataclass(frozen=True)
class Shutdown(Message):
    pass


# --- events: engine -> companion ---------------------------------------------------------------


@_message("stage")
@dataclass(frozen=True)
class Stage(Message):
    stage: EngineStage
    detail: str = ""  # English, for the log
    packs: tuple[str, ...] = ()  # the missing ones
    can: tuple[EngineAbility, ...] = ()  # "ready" is all of it

    def able(self, what: EngineAbility) -> bool:
        return self.stage == "ready" or what in self.can


@_message("fault")
@dataclass(frozen=True)
class Fault(Message):
    code: FaultCode
    detail: str = ""  # English, for the log


@_message("devices_found")
@dataclass(frozen=True)
class DevicesFound(Message):
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()
    input: str = ""  # in use
    output: str = ""
    headphones: bool = False  # the output looks like headphones: no echo to expect


@_message("level")
@dataclass(frozen=True)
class Level(Message):
    """About 20 times per second while the microphone is open."""

    mic: float  # 0..1, perceptual
    voice: float  # 0..1, probability that the person is speaking


@_message("speech_started")
@dataclass(frozen=True)
class SpeechStarted(Message):
    turn: int
    at: float


@_message("partial")
@dataclass(frozen=True)
class Partial(Message):
    """What was understood of the open turn so far; the first `stable` characters will not change."""

    turn: int
    text: str
    stable: int = 0


@_message("sentence")
@dataclass(frozen=True)
class Sentence(Message):
    """A finished sentence of a turn that is still open: the assistant may already think about it."""

    turn: int
    index: int
    text: str


@_message("paused")
@dataclass(frozen=True)
class Paused(Message):
    """The person stopped for a moment. `text` is the whole turn; `finished` is how likely it is
    that the turn is over; the turn ends `wait` seconds after `at` unless the person goes on."""

    turn: int
    text: str
    finished: float
    at: float
    wait: float


@_message("resumed")
@dataclass(frozen=True)
class Resumed(Message):
    turn: int


@_message("turn_ended")
@dataclass(frozen=True)
class TurnEnded(Message):
    """`text` is empty when it was only noise."""

    turn: int
    text: str
    started: float
    ended: float  # when the voice stopped
    decode_ms: int = 0


@_message("dictation_opened")
@dataclass(frozen=True)
class DictationOpened(Message):
    """The microphone is open: from now on nothing is lost."""

    dictation: int


@_message("dictation_text")
@dataclass(frozen=True)
class DictationText(Message):
    """What was said so far; the first `stable` characters will not change."""

    dictation: int
    text: str
    stable: int = 0


@_message("dictation_ended")
@dataclass(frozen=True)
class DictationEnded(Message):
    """`text` is empty when nobody spoke. Without "finish" when nobody speaks for minutes."""

    dictation: int
    text: str
    seconds: float  # that the microphone was heard
    wait_ms: int = 0  # from the end of the listening to this


@_message("suspected")
@dataclass(frozen=True)
class Suspected(Message):
    """Someone may be interrupting: the reply was lowered. `text` is what was understood so far."""

    reply: int
    on: bool


@_message("interrupted")
@dataclass(frozen=True)
class Interrupted(Message):
    reply: int
    heard: str  # the words of the reply that were played
    at: float


@dataclass(frozen=True)
class WordTime:
    """A word of a piece: seconds from the start of the piece and its characters."""

    start: float
    end: float
    first: int
    last: int


@_message("speech_track")
@dataclass(frozen=True)
class SpeechTrack(Message):
    """A piece is about to play: its first sample leaves the speaker at `at`. It is told again, with a later
    `at`, when the voice had to stop in the middle to wait for the rest of its sound."""

    reply: int
    piece: int
    text: str
    at: float
    seconds: float
    words: tuple[WordTime, ...] = ()
    mouth: str = ""  # base64 of uint8, MOUTH_CHANNELS per frame, MOUTH_RATE frames per second


@_message("speech_ended")
@dataclass(frozen=True)
class SpeechEnded(Message):
    reply: int
    how: SpeechEnd
    at: float


@_message("voice_timing")
@dataclass(frozen=True)
class VoiceTiming(Message):
    """How long the first piece of a reply took to be synthesized (for the latency display)."""

    reply: int
    synth_ms: int


@_message("woke")
@dataclass(frozen=True)
class Woke(Message):
    phrase: str
    score: float
    at: float


@_message("take")
@dataclass(frozen=True)
class Take(Message):
    """One recorded take of a wake phrase. `similarity` compares it with the ones before (0..1)."""

    phrase: str
    verdict: TakeVerdict
    take: str = ""
    heard: str = ""
    similarity: float = 0.0
    seconds: float = 0.0
    threshold: float = 0.0  # suggested for the takes so far


@_message("probe_result")
@dataclass(frozen=True)
class EchoProbeResult(Message):
    heard: bool  # the microphone hears the loudspeaker
    removed_db: float  # how much of it was removed


@_message("load")
@dataclass(frozen=True)
class Load(Message):
    """Now and then: what the engine costs."""

    cpu_percent: float  # of one core
    memory_mb: int


Command = (
    Configure | SetActivity | SetMuted | Dictate | Say | Release | Hush | Enroll | EchoProbe | ListDevices | Shutdown
)
Event = (
    Stage
    | Fault
    | DevicesFound
    | Level
    | SpeechStarted
    | Partial
    | Sentence
    | Paused
    | Resumed
    | TurnEnded
    | DictationOpened
    | DictationText
    | DictationEnded
    | Suspected
    | Interrupted
    | SpeechTrack
    | SpeechEnded
    | VoiceTiming
    | Woke
    | Take
    | EchoProbeResult
    | Load
)


# --- encoding ----------------------------------------------------------------------------------


class ProtocolError(ValueError):
    """A line that is not a valid message."""


def _plain(value: object) -> object:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    if isinstance(value, float):
        return round(value, 6)
    return value


def encode(message: Message) -> str:
    """One line of JSON, without the line break."""
    body = _plain(message)
    assert isinstance(body, dict)
    return json.dumps({"t": _NAMES[type(message)], **body}, ensure_ascii=False, separators=(",", ":"))


_HINTS: dict[type[Any], dict[str, Any]] = {}


def _hints(cls: type[Any]) -> dict[str, Any]:
    if cls not in _HINTS:
        _HINTS[cls] = get_type_hints(cls)
    return _HINTS[cls]


def _read(hint: Any, value: object, where: str) -> object:  # noqa: ANN401 - a typing construct
    origin = get_origin(hint)
    if origin is Literal:
        if value not in get_args(hint):
            raise ProtocolError(f"{where}: {value!r} is not one of {get_args(hint)}")
        return value
    if origin is tuple:
        if not isinstance(value, list):
            raise ProtocolError(f"{where}: expected a list")
        return tuple(_read(get_args(hint)[0], item, where) for item in value)
    if origin in (Union, types.UnionType):
        inner = [arg for arg in get_args(hint) if arg is not type(None)]
        return None if value is None else _read(inner[0], value, where)
    if dataclasses.is_dataclass(hint):
        if not isinstance(value, dict):
            raise ProtocolError(f"{where}: expected an object")
        return _build(typing.cast("type[Any]", hint), value)
    if hint is float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ProtocolError(f"{where}: expected a number")
        return float(value)
    if hint is int and isinstance(value, bool) or not isinstance(value, hint):
        raise ProtocolError(f"{where}: expected {getattr(hint, '__name__', hint)}")
    return value


def _build(cls: type[Any], body: dict[str, object]) -> Any:  # noqa: ANN401 - any registered dataclass
    hints = _hints(cls)
    known = {f.name for f in dataclasses.fields(cls)}
    values = {
        name: _read(hints[name], value, f"{cls.__name__}.{name}") for name, value in body.items() if name in known
    }
    try:
        return cls(**values)
    except TypeError as exc:
        raise ProtocolError(f"{cls.__name__}: {exc}") from None


def decode(line: str | bytes) -> Message | None:
    """The message of a line; None when its name is unknown (another version). Raises ProtocolError
    when the line is not a message at all or a field has the wrong type."""
    try:
        body = json.loads(line)
    except (ValueError, RecursionError) as exc:
        raise ProtocolError(f"not JSON: {exc}") from None
    if not isinstance(body, dict) or not isinstance(body.get("t"), str):
        raise ProtocolError("not a message")
    cls = _REGISTRY.get(body["t"])
    if cls is None:
        return None
    return typing.cast(Message, _build(cls, body))
