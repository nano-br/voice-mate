"""An engine with an invented sound card and invented models: everything is instant and silent."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.light.audio.clip import RATE
from app.light.audio.devices import Block, DeviceError
from app.light.audio.resample import Audio
from app.light.engine import Engine
from app.light.hearing.recognizer import Transcript, Word
from app.light.hearing.voice import WINDOW, VoiceWindow
from app.light.models import Hearing
from app.light.speaking.lipsync import LipSync
from app.light.speaking.synthesizer import VOICE_RATE, Saying, Synthesizer
from app.light.wake.embedder import HOP
from app.protocol.live import Configure, EngineAbility, Message, Mood, SpokenName, Stage

CONFIG = Configure(models_dir="nowhere", stt_pack="stt-quality", voice_pack="voice", language="en")
LIPS = LipSync()


def voice(seconds: float) -> Audio:
    """Something noise suppression takes for a person: harmonics that come and go."""
    t = np.arange(int(seconds * RATE)) / RATE
    tone = sum(np.sin(2 * np.pi * 140 * k * t) / k for k in range(1, 12))
    return np.asarray(0.12 * tone * (0.65 + 0.35 * np.sin(2 * np.pi * 4 * t)), np.float32)


class Loudness:
    """Voice is whatever is loud."""

    def __init__(self) -> None:
        self.restart()

    def restart(self) -> None:
        self._pending = np.zeros(0, np.float32)
        self._position = 0

    def push(self, block: Audio) -> Iterator[VoiceWindow]:
        self._pending = np.concatenate([self._pending, block])
        while len(self._pending) >= WINDOW:
            window, self._pending = self._pending[:WINDOW], self._pending[WINDOW:]
            self._position += WINDOW
            yield VoiceWindow(self._position, float(np.sqrt((window**2).mean()) > 0.01))


class Sameness:
    """An embedding for every 80 ms: one direction for sound, another for silence."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._pending = np.zeros(0, np.float32)

    def push(self, block: Audio) -> Any:  # noqa: ANN401
        self._pending = np.concatenate([self._pending, block])
        count = len(self._pending) // HOP
        blocks = self._pending[: count * HOP].reshape(count, HOP)
        self._pending = self._pending[count * HOP :]
        out = np.zeros((count, 96), np.float32)
        loud = np.sqrt((blocks**2).mean(axis=1)) > 0.01 if count else np.zeros(0, bool)
        out[loud, 0] = 1.0
        out[~loud, 1] = 1.0
        return out

    def phrase(self, audio: Audio) -> Any:  # noqa: ANN401
        self.reset()
        found = self.push(np.concatenate([audio, np.zeros(-len(audio) % HOP, np.float32)]))
        self.reset()
        return found


@dataclass
class FakeStream:
    alive: bool = True
    volume: float = 1.0
    closed: bool = False

    def close(self) -> None:
        self.closed = True

    def time_of(self, position: int) -> float:
        return position / VOICE_RATE


@dataclass
class FakeCard:
    """`put` is where the engine wants the microphone's blocks; `mixer` what it plays."""

    broken: str = ""  # "microphone", "loopback" or "loudspeaker"
    opened: list[str] = field(default_factory=list)
    put: Callable[[Block], None] | None = None
    mixer: Any = None
    microphone: FakeStream | None = None
    loopback: FakeStream | None = None
    loudspeaker: FakeStream | None = None

    def microphones(self) -> list[str]:
        return ["Desk microphone"]

    def loudspeakers(self) -> list[str]:
        return ["Speakers", "USB Headset"]

    def default_names(self) -> tuple[str, str]:
        return "Desk microphone", "Speakers"

    def close(self) -> None: ...

    def open_microphone(self, name: str, put: Callable[[Block], None]) -> FakeStream:
        self.opened.append("microphone")
        if self.broken == "microphone":
            raise DeviceError("in use")
        self.put = put
        self.microphone = FakeStream()
        return self.microphone

    def open_loopback(self, name: str, put: Callable[[Block], None]) -> FakeStream:
        self.opened.append("loopback")
        if self.broken == "loopback":
            raise DeviceError("there is none")
        self.loopback = FakeStream()
        return self.loopback

    def open_loudspeaker(self, name: str, mixer: Any) -> FakeStream:  # noqa: ANN401
        self.opened.append("loudspeaker")
        if self.broken == "loudspeaker":
            raise DeviceError("unplugged")
        self.mixer = mixer
        self.loudspeaker = FakeStream()
        return self.loudspeaker


@dataclass
class FakeModels:
    says: Callable[[Audio], str] = lambda audio: "open the budget file please."
    absent: tuple[str, ...] = ()
    broken: str = ""
    slow: threading.Event | None = None  # the recognizer loads when it is set
    breath: threading.Event | None = None  # the voice speaks when it is set
    pause: threading.Event | None = None  # it says the second half of a piece when it is set
    halves: int = 0  # that it has said
    decoded: list[int] = field(default_factory=list)
    spoken: list[str] = field(default_factory=list)
    moods: list[Mood] = field(default_factory=list)
    tuned: list[tuple[int, float, float, tuple[SpokenName, ...]]] = field(default_factory=list)

    def missing(self) -> tuple[str, ...]:
        return self.absent

    def hearing(self) -> Hearing:
        if self.slow is not None:
            self.slow.wait(5)
        if self.broken == "loading":
            raise OSError("not a model")
        return Hearing(self, self)

    def voice(self) -> Synthesizer:
        return self

    def detector(self) -> Any:  # noqa: ANN401
        return Loudness()

    def embedder(self) -> Any:  # noqa: ANN401
        return Sameness()

    def transcribe(self, audio: Audio) -> Transcript:
        if self.broken == "decoding" and len(audio) != RATE:  # the warm up is a second of silence
            raise RuntimeError("bad clip")
        self.decoded.append(len(audio))
        text = self.says(audio) if float(np.abs(audio).max(initial=0)) > 0.01 else ""
        spoken = text.split()
        step = len(audio) / RATE / max(1, len(spoken))
        return Transcript(text, tuple(Word(w, i * step, (i + 1) * step) for i, w in enumerate(spoken)))

    def finished(self, audio: Audio) -> float:
        return 0.95

    def tune(self, voice: int, speed: float, size: float, names: tuple[SpokenName, ...] = ()) -> None:
        self.tuned.append((voice, speed, size, names))

    def speak(self, text: str, language: str, mood: Mood = "", ahead: float = 0.0) -> Saying:
        self.spoken.append(text)
        self.moods.append(mood)
        if self.breath is not None:
            self.breath.wait(5)
        audio = np.full(int(0.06 * len(text) * VOICE_RATE), 0.1, np.float32)
        return Saying(LIPS.follow(audio, VOICE_RATE, text), len(audio) / VOICE_RATE, self._sound(audio))

    def _sound(self, audio: Audio) -> Iterator[Audio]:
        for half in np.array_split(audio, 2):
            self.halves += 1
            yield half
            if self.pause is not None:
                self.pause.wait(5)
            if self.broken == "speaking":
                raise RuntimeError("out of breath")


class Bench:
    def __init__(self, models: FakeModels | None = None, card: FakeCard | None = None) -> None:
        self.models = models or FakeModels()
        self.card = card or FakeCard()
        self.sent: list[Message] = []
        self.engine = Engine(self.sent.append, cards=lambda: self.card, models=lambda _config: self.models)  # type: ignore[arg-type,return-value]
        self._at = 0.0

    def ready(self, config: Configure = CONFIG) -> Bench:
        self.engine.post(config)
        self.until(Stage, lambda stage: stage.stage == "ready")
        return self

    def works(self, what: EngineAbility) -> Bench:
        """Until that part of it does."""
        self.until(Stage, lambda stage: stage.able(what))
        return self

    def do(self, *commands: Message) -> None:
        for command in commands:
            self.engine.post(command)
        self.settle()

    def hear(self, *sounds: Audio | float, wait: bool = True) -> None:
        """Voices, and numbers for seconds of silence. `wait=False`: the workers are not done yet."""
        for sound in sounds:
            audio = np.zeros(int(sound * RATE), np.float32) if isinstance(sound, float) else sound
            for start in range(0, len(audio) // 160 * 160, 160):
                self._at += 0.01
                assert self.card.put is not None
                self.card.put(Block("microphone", audio[start : start + 160], self._at))
                self.settle() if wait else self.passes()  # the decodes come back before the next 10 ms

    def echoes(self, sound: Audio, echo: float) -> None:
        """The computer plays `sound`, and the microphone hears part of it 40 ms later."""
        late = np.float32(echo) * np.concatenate([np.zeros(640, np.float32), sound])[: len(sound)]
        room = np.random.default_rng(1).normal(0, 0.0005, len(sound)).astype(np.float32)
        for start in range(0, len(sound) // 160 * 160, 160):
            self._at += 0.01
            assert self.card.put is not None
            self.card.put(Block("loopback", sound[start : start + 160], self._at))
            self.card.put(Block("microphone", (late + room)[start : start + 160], self._at))
            self.settle()

    def waits(self, seconds: float) -> None:
        """Real time, for what goes by the clock."""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.engine.step(0.02)

    def play(self, seconds: float) -> Audio:
        """The loudspeaker asks for this much sound."""
        heard = [self.card.mixer.read(441) for _ in range(int(seconds * 100))]
        self.engine.step(0)
        return np.concatenate(heard)

    def passes(self) -> None:
        """What is in the queue, whatever the workers are doing."""
        while not self.engine.idle:
            self.engine.step(0)

    def settle(self) -> None:
        """Until nothing else is going to happen by itself."""
        end = time.monotonic() + 5
        while self.engine.busy and time.monotonic() < end:
            self.engine.step(0.002)

    def until[M: Message](self, kind: type[M], accept: Callable[[M], bool] = lambda message: True) -> M:
        end = time.monotonic() + 5
        while time.monotonic() < end:
            for message in self.sent:
                if isinstance(message, kind) and accept(message):
                    return message
            self.engine.step(0.02)
        raise AssertionError(f"no {kind.__name__} in {[type(message).__name__ for message in self.sent]}")

    def of[M: Message](self, kind: type[M]) -> Sequence[M]:
        return [message for message in self.sent if isinstance(message, kind)]
