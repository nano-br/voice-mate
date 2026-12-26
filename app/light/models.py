"""Where the engine gets its models: the packs installed in the models folder."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, cast

from app.light.audio.resample import Audio
from app.light.hearing import recognizer
from app.light.hearing.recognizer import Recognizer
from app.light.hearing.smart_turn import SmartTurn
from app.light.hearing.voice import VoiceDetector
from app.light.runtime import worker_threads
from app.light.speaking.kitten import KittenVoice
from app.light.speaking.lipsync import LipSync
from app.light.speaking.synthesizer import SupertonicVoice, Synthesizer
from app.light.wake.embedder import Embedder
from app.modelstore.catalog import PackId, missing, pack_dir
from app.protocol.live import Configure


class TurnModel(Protocol):
    def finished(self, audio: Audio) -> float: ...


@dataclass(frozen=True)
class Hearing:
    """What the recognition thread owns."""

    recognizer: Recognizer
    turn: TurnModel


class Models(Protocol):
    """Everything is loaded when asked for, on the thread that will use it."""

    def missing(self) -> tuple[str, ...]: ...

    def hearing(self) -> Hearing: ...

    def voice(self) -> Synthesizer: ...

    def detector(self) -> VoiceDetector: ...

    def embedder(self) -> Embedder: ...


class InstalledModels:
    def __init__(self, config: Configure) -> None:
        self._config = config
        self._root = Path(config.models_dir)
        self._core = pack_dir(self._root, "core")
        self._threads = worker_threads(config.threads)

    def missing(self) -> tuple[str, ...]:
        chosen = (self._config.stt_pack, self._config.voice_pack)
        return missing(self._root, ["core", *(cast("PackId", pack) for pack in chosen if pack)])

    def hearing(self) -> Hearing:
        folder = pack_dir(self._root, cast("PackId", self._config.stt_pack))
        return Hearing(
            recognizer.load(folder, self._threads),
            SmartTurn(self._core / "smart-turn-v3.2-cpu.onnx", self._threads),
        )

    def voice(self) -> Synthesizer:
        config = self._config
        folder = pack_dir(self._root, cast("PackId", config.voice_pack))
        voice: Synthesizer
        if config.voice_pack == "voice-pt":
            voice = KittenVoice(folder, self._threads)
        else:
            voice = SupertonicVoice(folder, self._threads, LipSync())
        voice.tune(config.voice, config.voice_speed, config.voice_size, config.names)
        return voice

    def detector(self) -> VoiceDetector:
        return VoiceDetector(self._core / "silero_vad.onnx")

    def embedder(self) -> Embedder:
        return Embedder(self._core)
