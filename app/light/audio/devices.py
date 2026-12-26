"""The sound card: microphone, what the computer is playing (loopback) and the loudspeaker.

WASAPI in shared mode through PyAudioWPatch, always at the rate and channels of each device.
Captured blocks go to a queue with the time of their last sample; nothing is computed in the
sound card's threads.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Final, Literal

import numpy as np

from app.light.audio.resample import Audio, BlockResampler, block_rate
from app.light.speaking.mixer import SpeechMixer
from app.light.speaking.synthesizer import VOICE_RATE

if TYPE_CHECKING:
    import pyaudiowpatch

log = logging.getLogger(__name__)

_RATE: Final = 16000
Source = Literal["microphone", "loopback"]


class DeviceError(Exception):
    """The device is not there, or Windows refused to open it."""


@dataclass(frozen=True)
class Block:
    """A few milliseconds of mono sound at 16 kHz."""

    source: Source
    audio: Audio
    at: float  # perf_counter of its last sample


def _mono(data: bytes, channels: int) -> Audio:
    samples = np.frombuffer(data, np.float32)
    return samples if channels == 1 else samples.reshape(-1, channels).mean(axis=1, dtype=np.float32)


class Capture:
    """An open input. Blocks are resampled in the device's thread: one small matrix product."""

    def __init__(
        self, audio: pyaudiowpatch.PyAudio, device: dict[str, Any], source: Source, put: Callable[[Block], None]
    ) -> None:
        import pyaudiowpatch

        self.name = str(device["name"])
        self._source = source
        self._put = put
        self._channels = int(device["maxInputChannels"])
        rate = int(device["defaultSampleRate"])
        self._resampler = BlockResampler(rate, _RATE)
        self._complete = pyaudiowpatch.paContinue
        try:
            self._stream = audio.open(
                format=pyaudiowpatch.paFloat32,
                channels=self._channels,
                rate=rate,
                input=True,
                input_device_index=int(device["index"]),
                frames_per_buffer=self._resampler.source_block,
                stream_callback=self._heard,
            )
        except (OSError, ValueError) as error:
            raise DeviceError(f"{source}: {error}") from error

    def _heard(self, data: bytes, frames: int, clock: dict[str, float], status: int) -> tuple[None, int]:
        if frames == self._resampler.source_block:
            age = max(0.0, clock["current_time"] - clock["input_buffer_adc_time"]) if clock else 0.0
            length = frames / self._resampler.source_block / self._resampler.rate
            at = time.perf_counter() - min(0.2, max(0.0, age - length))
            self._put(Block(self._source, self._resampler.push(_mono(data, self._channels)), at))
        return None, self._complete

    @property
    def alive(self) -> bool:
        return bool(self._stream.is_active())

    def close(self) -> None:
        _close(self._stream)


class Playback:
    """An open output that plays whatever the mixer has."""

    def __init__(self, audio: pyaudiowpatch.PyAudio, device: dict[str, Any], mixer: SpeechMixer) -> None:
        import pyaudiowpatch

        self.name = str(device["name"])
        self.volume = 1.0
        self._mixer = mixer
        self._channels = min(2, int(device["maxOutputChannels"]))
        rate = int(device["defaultSampleRate"])
        self._resampler = BlockResampler(VOICE_RATE, rate)
        self._complete = pyaudiowpatch.paContinue
        self._clock: deque[tuple[int, float]] = deque(maxlen=400)  # (position, time it is heard)
        self._lock = threading.Lock()
        try:
            self._stream = audio.open(
                format=pyaudiowpatch.paFloat32,
                channels=self._channels,
                rate=rate,
                output=True,
                output_device_index=int(device["index"]),
                frames_per_buffer=self._resampler.target_block,
                stream_callback=self._wanted,
            )
        except (OSError, ValueError) as error:
            raise DeviceError(f"loudspeaker: {error}") from error

    def _wanted(self, _data: None, frames: int, clock: dict[str, float], status: int) -> tuple[bytes, int]:
        if frames != self._resampler.target_block:
            return bytes(4 * frames * self._channels), self._complete
        delay = clock["output_buffer_dac_time"] - clock["current_time"] if clock else 0.0
        with self._lock:
            self._clock.append((self._mixer.position, time.perf_counter() + min(0.5, max(0.0, delay))))
        sound = self._resampler.push(self._mixer.read(self._resampler.source_block))
        sound = np.clip(sound * self.volume, -1.0, 1.0).astype(np.float32)
        return np.repeat(sound, self._channels).tobytes(), self._complete

    def time_of(self, position: int) -> float:
        """When a sample of the mixer is heard."""
        with self._lock:
            known = list(self._clock)
        if not known:
            return time.perf_counter()
        start, at = min(known, key=lambda pair: abs(pair[0] - position))
        return at + (position - start) / VOICE_RATE

    @property
    def alive(self) -> bool:
        return bool(self._stream.is_active())

    def close(self) -> None:
        _close(self._stream)


class SilentPlayback:
    """No loudspeaker: the mixer is read by the clock, so a reply still ends, and its words still
    reach the captions and the mouth."""

    alive = True

    def __init__(self, mixer: SpeechMixer, clock: Callable[[], float]) -> None:
        self.volume = 1.0
        self._mixer = mixer
        self._clock = clock
        self._first, self._start = mixer.position, clock()

    def advance(self) -> None:
        due = self._first + int((self._clock() - self._start) * VOICE_RATE) - self._mixer.position
        if due > 0:
            self._mixer.read(due)

    def time_of(self, position: int) -> float:
        return self._start + (position - self._first) / VOICE_RATE

    def close(self) -> None: ...


class SoundCard:
    """The devices as PortAudio sees them. Made again whenever Windows' defaults change."""

    def __init__(self) -> None:
        import pyaudiowpatch

        self._audio = pyaudiowpatch.PyAudio()
        try:
            wasapi = self._audio.get_host_api_info_by_type(pyaudiowpatch.paWASAPI)
        except OSError as error:
            self._audio.terminate()
            raise DeviceError(f"no WASAPI: {error}") from error
        self._default_input = int(wasapi["defaultInputDevice"])
        self._default_output = int(wasapi["defaultOutputDevice"])
        self._devices = [
            device
            for device in (self._audio.get_device_info_by_index(i) for i in range(self._audio.get_device_count()))
            if device["hostApi"] == wasapi["index"]
        ]

    def close(self) -> None:
        self._audio.terminate()

    def microphones(self) -> list[str]:
        return [str(d["name"]) for d in self._devices if d["maxInputChannels"] > 0 and not d.get("isLoopbackDevice")]

    def loudspeakers(self) -> list[str]:
        return [str(d["name"]) for d in self._devices if d["maxOutputChannels"] > 0]

    def default_names(self) -> tuple[str, str]:
        """(microphone, loudspeaker) that Windows uses; "" without one."""
        names = {int(device["index"]): str(device["name"]) for device in self._devices}
        return names.get(self._default_input, ""), names.get(self._default_output, "")

    def open_microphone(self, name: str, put: Callable[[Block], None]) -> Capture:
        return Capture(self._audio, self._find(name, "maxInputChannels", self._default_input), "microphone", put)

    def open_loudspeaker(self, name: str, mixer: SpeechMixer) -> Playback:
        return Playback(self._audio, self._find(name, "maxOutputChannels", self._default_output), mixer)

    def open_loopback(self, name: str, put: Callable[[Block], None]) -> Capture:
        """What is leaving through that loudspeaker, whoever is playing it."""
        output = self._find(name, "maxOutputChannels", self._default_output)
        for device in self._devices:
            if device.get("isLoopbackDevice") and str(output["name"]) in str(device["name"]):
                return Capture(self._audio, device, "loopback", put)
        raise DeviceError(f"loopback: none for {output['name']}")

    def _find(self, name: str, channels: str, default: int) -> dict[str, Any]:
        """The device with that name; the default one if there is none (it was unplugged)."""
        usable = [d for d in self._devices if d[channels] > 0 and not d.get("isLoopbackDevice")]
        chosen = [d for d in usable if name and d["name"] == name] or [d for d in usable if d["index"] == default]
        if not chosen:
            raise DeviceError("no device")
        return dict(chosen[0])


def _close(stream: Any) -> None:  # noqa: ANN401 (PyAudioWPatch has no types)
    try:
        stream.stop_stream()
        stream.close()
    except OSError as error:  # the device is already gone
        log.debug("closing a stream: %s", error)


def supported(rate: int) -> bool:
    """Whether a device rate can be converted in whole blocks."""
    try:
        block_rate(rate, _RATE, VOICE_RATE)
    except ValueError:
        return False
    return True
