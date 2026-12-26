"""The light engine: one thread owns the conversation, the others only bring things to its queue.

Sound arrives in blocks of 10 ms, commands as messages, transcripts and synthesized speech from
the workers. Each is handled in well under a millisecond, so nothing needs a lock.
"""

from __future__ import annotations

import logging
import queue
import re
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from typing import Final

import numpy as np

from app.light.audio.clip import RATE, ClipBuffer
from app.light.audio.devices import Block, Capture, DeviceError, Playback, SilentPlayback, SoundCard
from app.light.audio.echo_meter import EchoMeter
from app.light.audio.endpoints import DefaultDevices, microphone_access
from app.light.audio.frontend import FrontEnd
from app.light.audio.resample import Audio
from app.light.hearing.dictation import Dictation, Stretch
from app.light.hearing.listener import Heard, Job, Playing, TurnListener
from app.light.hearing.policy import TurnPolicy
from app.light.hearing.recognizer import Transcript
from app.light.hearing.voice import WINDOW, VoiceDetector, VoiceWindow
from app.light.models import Hearing, InstalledModels, Models
from app.light.speaking.mixer import Clip, SpeechMixer
from app.light.speaking.ready import ReadyVoice
from app.light.speaking.synthesizer import Saying
from app.light.standby import Recorded, Standby, Suspect, Wakened
from app.light.workers import NORMAL, URGENT, Failed, Loaded, Worker
from app.protocol.live import (
    Configure,
    DevicesFound,
    Dictate,
    DictationEnded,
    EchoProbe,
    EchoProbeResult,
    EngineAbility,
    EngineActivity,
    EngineStage,
    Enroll,
    Fault,
    FaultCode,
    Hush,
    Interrupted,
    Level,
    ListDevices,
    Load,
    Message,
    Release,
    Say,
    SetActivity,
    SetMuted,
    ShortSaying,
    Shutdown,
    SpeechEnded,
    SpeechTrack,
    Stage,
    Suspected,
    VoiceTiming,
    Woke,
)

log = logging.getLogger(__name__)

_LEVEL_S: Final = 0.05
_CHECK_DEVICES_S: Final = 2.0
_REPORT_LOAD_S: Final = 5.0
_LEAVE_S: Final = 0.5  # the loudspeaker opened only for one reply closes this long after it
_LASTED_S: Final = 10.0  # a loopback that stopped sooner than this would only stop again
_TURN_CONTEXT: Final = 8 * RATE  # what the turn detector listens to
_REMEMBERED: Final = 12 * RATE  # a request said right after the wake phrase is still heard
_BEFORE_WAKE: Final = int(0.25 * RATE)
_BEFORE_KEYS: Final = int(0.2 * RATE)  # some people press the keys of a dictation while they begin to speak
_LAST_WORD_S: Final = 1.0  # a microphone that died does not keep a dictation open
_PRIORITY: Final = {"check": URGENT, "pause": URGENT + 1, "rolling": NORMAL}
_TUNING: Final = "voice", "voice_speed", "voice_size", "names"  # what the voice takes without loading again
_HEADPHONES: Final = re.compile(
    r"head(phone|set)|fone|auricular|earbud|airpod|buds|наушник|гарнитур|耳机", re.IGNORECASE
)
_FAULTS: Final[dict[str, tuple[FaultCode, FaultCode]]] = {
    # worker: (its model does not load, one task failed)
    "recognition": ("model_broken", "recognition_failed"),
    "voice": ("model_broken", "voice_failed"),
}


@dataclass(frozen=True)
class _Sound:
    """The first sound of a piece, or more of it."""

    clip: Clip
    audio: Audio
    whole: bool  # nothing else comes
    hold: bool
    waited: float | None = None  # seconds until the first one


@dataclass(frozen=True)
class _Read:
    """A stretch of a dictation came back from the recognizer."""

    dictation: int
    stretch: Stretch
    transcript: Transcript | None  # None: it failed
    seconds: float


class Engine:
    def __init__(
        self,
        send: Callable[[Message], None],
        *,
        cards: Callable[[], SoundCard] = SoundCard,
        models: Callable[[Configure], Models] = InstalledModels,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._send = send
        self._cards = cards
        self._models = models
        self._clock = clock
        self._inbox: queue.SimpleQueue[object] = queue.SimpleQueue()
        self._recognition: Worker[Hearing] = Worker("recognition", self.post, helper=True)
        self._aside = ThreadPoolExecutor(1, "turn")
        self._speaking: Worker[ReadyVoice] = Worker("voice", self.post)
        self._to_rehearse: deque[ShortSaying] = deque()
        self._mixer = SpeechMixer()
        self._config: Configure | None = None
        self._absent: tuple[str, ...] = ()  # packs that are not installed
        self._sources: dict[str, tuple[object, ...] | None] = {}  # what each worker loads its model from
        self._loaded: set[str] = set()
        self._broken: dict[str, str] = {}  # the ones whose model does not load, and why
        self._stage: Stage | None = None  # the last one told
        self._activity: EngineActivity = "off"
        self._muted = False
        self._newest_reply = 0  # what belongs to one before it is not wanted any more
        self._last_reply = 0  # the highest one somebody asked for
        self._released = 0  # the highest one that was let go, maybe before its first sound was ready
        self._card: SoundCard | None = None
        self._microphone: Capture | None = None
        self._loopback: Capture | None = None
        self._loopback_since = 0.0
        self._loopback_missed = False
        self._playback: Playback | SilentPlayback | None = None
        self._idle_since: float | None = None  # nothing to play, out of a conversation
        self._defaults: DefaultDevices | None = None
        self._endpoints: tuple[str | None, str | None] = (None, None)
        self._detector: VoiceDetector | None = None
        self._listener: TurnListener | None = None
        self._standby: Standby | None = None
        self._dictation: Dictation | None = None  # the one that has the microphone
        self._dictations: dict[int, Dictation] = {}  # with those whose last words are still being read
        self._finish_by: float | None = None
        self._front: FrontEnd | None = None
        self._clip = ClipBuffer()
        self._windows: deque[VoiceWindow] = deque(maxlen=_REMEMBERED // WINDOW)
        self._woke: Wakened | None = None
        self._trouble: Fault | None = None  # the last one told about the sound card
        self._next_level = self._next_check = self._next_load = 0.0
        self._cpu_before = (clock(), time.process_time())
        self._loudest = 0.0
        self._voice = 0.0

    # --- the loop ------------------------------------------------------------------------------

    def post(self, item: object) -> None:
        """From any thread."""
        self._inbox.put(item)

    @property
    def idle(self) -> bool:
        """Nothing is waiting in the queue."""
        return self._inbox.empty()

    @property
    def busy(self) -> bool:
        """Something is waiting or being worked on."""
        return not self.idle or self._recognition.busy or self._speaking.busy or self._may_rehearse

    def run(self) -> None:
        """Until `Shutdown`."""
        self._send(Stage("starting"))
        while self.step(0.02 if self._playback else 0.25):
            pass
        self._close_sound()
        self._speaking.stop()
        self._recognition.stop()
        self._aside.shutdown(wait=False)

    def step(self, timeout: float) -> bool:
        """Handles the next thing in the queue, if one comes in time. False at the end."""
        try:
            item: object = self._inbox.get(timeout=timeout)
        except queue.Empty:
            item = None
        if isinstance(item, Shutdown):
            return False
        try:
            if item is not None:
                self._handle(item)
            if isinstance(self._playback, SilentPlayback):
                self._playback.advance()
            self._spoken()
            self._housekeeping()
        except Exception as error:
            log.exception("the engine could not handle %s", type(item).__name__)
            self._send(Fault("internal", repr(error)))
        return True

    def _handle(self, item: object) -> None:
        match item:
            case Block():
                self._hear(item)
            case Heard():
                if self._listener is not None:
                    self._listener.deliver(item)
            case _Read():
                if item.dictation in self._dictations:
                    self._dictations[item.dictation].deliver(item.stretch, item.transcript, item.seconds)
            case _Sound():
                if item.clip.reply < self._newest_reply:  # it was stopped while the voice worked on this piece
                    return
                hold = item.hold and item.clip.reply > self._released
                self._mixer.add(item.clip, item.audio, whole=item.whole, hold=hold)
                if item.clip.piece == 0 and item.waited is not None:
                    self._send(VoiceTiming(item.clip.reply, round(item.waited * 1000)))
            case Say():
                self._say(item)
            case Release():
                self._released = max(self._released, item.reply)
                self._mixer.release(item.reply)
            case Hush():
                self._hush(item.reply)
            case Loaded() | Failed():
                self._worker_changed(item)
            case SetMuted():
                self._mute(item.muted)
            case SetActivity():
                self._set_activity(item.activity)
            case Dictate():
                self._dictate(item)
            case Configure():
                self._configure(item)
            case Suspect():
                self._wake(item)
            case Recorded():
                self._send(Standby.take(item))
            case Enroll():
                if self._standby is not None:
                    self._standby.record(item)
            case ListDevices():
                self._list_devices()
            case EchoProbe():
                if self._front is not None:
                    self._front.meter = EchoMeter()
            case _:
                log.debug("nothing to do with %s", type(item).__name__)

    # --- settings and models -------------------------------------------------------------------

    def _configure(self, config: Configure) -> None:
        """The models that are installed work at once: the others may still be on their way."""
        before, self._config = self._config, config
        models = self._models(config)
        self._absent = models.missing()
        self._bring("recognition", ("core", config.stt_pack), self._recognition, models.hearing)
        fresh = self._bring("voice", (config.voice_pack,), self._speaking, lambda: ReadyVoice(models.voice()))
        if fresh or _changed(before, config, *_TUNING, "language", "ready"):
            tuning = config.voice, config.voice_speed, config.voice_size, config.names
            if self._sources["voice"] and not fresh and _changed(before, config, *_TUNING):
                self._speaking.do(lambda voice: voice.tune(*tuning))
            self._to_rehearse = deque(config.ready)
        if "core" not in self._absent:
            self._prepare_ears(config, before, models)
        if self._playback is not None:
            self._playback.volume = config.volume
        if self._listening and _changed(before, config, "input_device", "output_device", "remove_echo"):
            self._trouble = None
            self._open_sound()
        self._tell_stage()

    def _bring[Model](
        self, name: str, packs: tuple[str, ...], worker: Worker[Model], make: Callable[[], Model]
    ) -> bool:
        """Loads the model of a worker when it is another one, or was missing until now. Frees it when
        it is not needed any more."""
        config = self._config
        here = config is not None and all(pack and pack not in self._absent for pack in packs)
        source = (config.models_dir, config.threads, *packs) if config is not None and here else None
        if source == self._sources.setdefault(name, None) and name not in self._broken:
            return False
        self._sources[name] = source
        self._loaded.discard(name)
        self._broken.pop(name, None)
        if source is not None:
            worker.load(make)
        else:
            worker.unload()
        return source is not None

    def _prepare_ears(self, config: Configure, before: Configure | None, models: Models) -> None:
        if self._detector is None or self._standby is None:
            self._detector = models.detector()
            self._standby = Standby(models.embedder(), self._recognize)
        self._standby.configure(config.wake_phrases, config.wake_sensitivity)
        if self._listener is None:
            self._listener = TurnListener(
                emit=self._emit,
                submit=self._decode,
                time_of=self._time_of,
                speaker=self,
                policy=TurnPolicy(config.language, config.patience),
            )
        elif _changed(before, config, "language", "patience"):
            self._listener.policy = TurnPolicy(config.language, config.patience)
        self._listener.interruptions = config.interruptions

    def _tell_stage(self) -> None:
        works: dict[EngineAbility, bool] = {
            "hear": self._detector is not None,
            "speak": "voice" in self._loaded,
            "understand": "recognition" in self._loaded,
        }
        stage: EngineStage = "ready" if all(works.values()) else "resting"
        if self._broken:
            stage = "failed"
        elif self._absent:
            stage = "missing"
        elif any(source and name not in self._loaded for name, source in self._sources.items()):
            stage = "loading"
        can = tuple(what for what, does in works.items() if does)
        told = Stage(stage, "; ".join(self._broken.values()), self._absent, can)
        if told != self._stage:
            self._stage = told
            self._send(told)

    def _worker_changed(self, change: Loaded | Failed) -> None:
        if isinstance(change, Failed):
            code = _FAULTS[change.worker][0 if change.loading else 1]
            self._send(Fault(code, change.error))
            if not change.loading:
                return
            self._broken[change.worker] = change.error
            if change.worker == "recognition":
                self._tell_stage()  # who dictates learns why before the dictation ends
                for dictation in list(self._dictations.values()):
                    dictation.give_up()
                self._check_dictation()
        elif self._sources.get(change.worker) is None:
            return  # it is not needed any more
        else:
            self._loaded.add(change.worker)
            self._warm_up(change.worker)
        self._tell_stage()

    def _warm_up(self, worker: str) -> None:
        """The first run of a model is several times slower: better now than in the first turn."""
        if worker == "voice":
            language = self._config.language if self._config else "en"
            self._speaking.do(lambda voice: _nothing(*voice.speak("Ok.", language).sound))
        else:
            silence = np.zeros(RATE, np.float32)
            self._recognition.do(
                lambda models: _nothing(models.recognizer.transcribe(silence), models.turn.finished(silence))
            )

    # --- listening -----------------------------------------------------------------------------

    @property
    def _listening(self) -> bool:
        """Somebody needs the microphone."""
        return self._activity != "off" or self._dictation is not None

    def _set_activity(self, activity: EngineActivity) -> None:
        before, self._activity = self._activity, activity
        if activity == before:
            return
        self._leave_standby()
        if activity == "off":
            self._close_voice()
        elif self._microphone is None:
            self._trouble = None
            self._open_sound()
        elif activity == "live":
            self._open_voice()  # the microphone stays open: the request may already be on its way
        else:
            self._close_voice()
        self._begin(activity == "live")

    def _leave_standby(self) -> None:
        lost = self._standby.reset() if self._standby is not None else None
        if lost is not None:
            self._send(lost)

    def _begin(self, live: bool) -> None:
        """Ready for the first turn, which may have begun together with the wake phrase."""
        woke, self._woke = self._woke, None
        listener = self._listener
        if listener is None:
            return
        if not live or woke is None or self._clip.end - woke.end > _REMEMBERED:
            listener.reset()
            return
        floor = max(0, woke.start - _BEFORE_WAKE) if woke.words else woke.end
        listener.reset(floor, woke.words)
        for window in [window for window in self._windows if window.end > floor]:
            listener.hear(window)

    def _wake(self, suspect: Suspect) -> None:
        if self._standby is None or self._activity != "standby" or self._dictation is not None:
            return
        woke = self._standby.confirm(suspect)
        if woke is not None:
            self._woke = woke
            self._send(Woke(woke.phrase, woke.score, self._time_of(woke.end)))

    def _mute(self, muted: bool) -> None:
        self._muted = muted
        if muted and self._listener is not None:
            self._listener.reset()

    def _hear(self, block: Block) -> None:
        if self._front is None or self._detector is None:
            return
        for clean in self._front.push(block):
            if self._muted and self._dictation is None:
                clean = np.zeros_like(clean)
            self._clip.append(clean)
            self._loudest = max(self._loudest, float(np.sqrt((clean**2).mean())))
            for window in self._detector.push(clean):
                self._voice = max(self._voice * 0.8, window.voice)
                self._follow(window)

    def _follow(self, window: VoiceWindow) -> None:
        self._windows.append(window)
        if self._dictation is not None:
            self._dictation.hear(window.voice, self._clip.read(window.end - WINDOW, window.end))
            self._check_dictation()
        elif self._standby is not None and (self._activity == "standby" or self._standby.recording):
            found = self._standby.hear(window, self._clip)
            if isinstance(found, Suspect):
                self._wake(found)
            elif found is not None:
                self._send(found)
        elif self._activity == "live" and self._listener is not None:
            self._listener.hear(window)

    def _time_of(self, position: int) -> float:
        return self._front.time_of(position) if self._front is not None else self._clock()

    def _decode(self, job: Job) -> None:
        audio = self._clip.read(job.start, job.end)
        turn = self._clip.read(max(job.turn_start, job.end - _TURN_CONTEXT), job.end) if job.kind == "pause" else None

        def task(models: Hearing) -> Heard:
            started = time.perf_counter()
            transcript, finished, failed = Transcript(), 1.0, False
            try:
                verdict = self._aside.submit(models.turn.finished, turn) if turn is not None else None
                transcript = models.recognizer.transcribe(audio) if len(audio) else transcript
                finished = verdict.result() if verdict is not None else finished
            except Exception as error:  # the listener waits for an answer, also for a bad one
                log.exception("a part of the conversation could not be read")
                self.post(Failed("recognition", False, repr(error)))
                failed = True
            return Heard(job, transcript, finished, time.perf_counter() - started, failed)

        self._recognition.do(task, _PRIORITY[job.kind])

    def _recognize(self, audio: Audio, done: Callable[[Transcript | None], object]) -> None:
        """For the wake phrase: what `done` returns comes back to the queue. Its sound has to be enough
        while the recognizer is not installed, or does not work."""

        def task(models: Hearing) -> object:
            try:
                return done(models.recognizer.transcribe(audio))
            except Exception as error:
                log.exception("a phrase could not be read")
                self.post(Failed("recognition", False, repr(error)))
                return done(None)

        if self._sources.get("recognition") is None or "recognition" in self._broken:
            self.post(done(None))
        else:
            self._recognition.do(task, URGENT)

    def _emit(self, event: Message) -> None:
        if isinstance(event, Suspected):
            self._mixer.lower(event.on)
        self._send(event)

    # --- dictation -----------------------------------------------------------------------------

    def _dictate(self, order: Dictate) -> None:
        if order.step == "start":
            self._begin_dictation(order.dictation)
        elif (dictation := self._dictations.get(order.dictation)) is None:
            return
        elif order.step == "finish":
            self._finish_by = self._clock() + _LAST_WORD_S
            dictation.finish()
        else:
            del self._dictations[order.dictation]
            dictation.cancel()
        self._check_dictation()

    def _begin_dictation(self, number: int) -> None:
        if self._dictation is not None:
            self._dictation.stop()
        self._hush(0)  # nobody talks over a dictation
        dictation = Dictation(
            number,
            emit=self._dictated,
            submit=lambda stretch, audio: self._read(number, stretch, audio),
            clock=self._clock,
        )
        self._dictation = self._dictations[number] = dictation
        self._finish_by = None
        if self._microphone is None:
            self._trouble = None
            self._open_sound()
            return
        for window in [window for window in self._windows if window.end > self._clip.end - _BEFORE_KEYS]:
            dictation.hear(window.voice, self._clip.read(window.end - WINDOW, window.end))

    def _check_dictation(self) -> None:
        """It stops listening after its last word, or by itself when nobody speaks for minutes. The
        microphone closes then, or goes back to the conversation."""
        if self._dictation is None or self._dictation.listening:
            return
        self._dictation = None
        if self._activity != "off":
            self._begin(self._activity == "live")
        elif self._playback is not None:
            self._close_ears()
        else:
            self._close_sound()

    def _read(self, number: int, stretch: Stretch, audio: Audio) -> None:
        def task(models: Hearing) -> _Read:
            started = time.perf_counter()
            transcript: Transcript | None = None
            try:
                transcript = models.recognizer.transcribe(audio)
            except Exception as error:
                log.exception("a stretch of the dictation could not be read")
                self.post(Failed("recognition", False, repr(error)))
            return _Read(number, stretch, transcript, time.perf_counter() - started)

        if self._sources.get("recognition") is None or "recognition" in self._broken:
            self.post(_Read(number, stretch, None, 0.0))
        else:
            self._recognition.do(task, _PRIORITY["pause" if stretch.urgent else "rolling"])

    def _dictated(self, event: Message) -> None:
        if isinstance(event, DictationEnded):
            self._dictations.pop(event.dictation, None)
        self._send(event)

    # --- speaking ------------------------------------------------------------------------------

    def playing(self) -> Playing | None:
        return self._mixer.playing()

    def interrupt(self, position: int) -> None:
        stopped = self._mixer.cut()
        self._mixer.lower(False)
        if stopped is not None:
            self._newest_reply = max(self._newest_reply, stopped[0] + 1)
            self._send(Interrupted(stopped[0], stopped[1], self._time_of(position)))
            self._send(SpeechEnded(stopped[0], "interrupted", self._clock()))

    def _hush(self, reply: int) -> None:
        reply = reply or self._last_reply
        self._newest_reply = max(self._newest_reply, reply + 1)  # its pieces still being synthesized
        playing = self._mixer.reply
        if playing is not None and playing <= reply:
            self._mixer.cut()
            self._send(SpeechEnded(playing, "cancelled", self._clock()))

    def _say(self, say: Say) -> None:
        config = self._config
        if config is None or self._sources.get("voice") is None or say.reply < self._newest_reply:
            return
        self._newest_reply = self._last_reply = say.reply
        self._open_voice()  # out of a conversation it opens for this reply only
        language = say.language or config.language

        def task(voice: ReadyVoice) -> _Sound | None:
            if say.reply < self._newest_reply:  # interrupted while it waited
                return None
            started: float | None = time.perf_counter()
            text = say.text.strip()
            clip = Clip(say.reply, say.piece, text, last=say.last)
            try:
                saying = voice.speak(text, language, say.mood, self._mixer.ahead()) if text else Saying()
                clip = replace(clip, speech=saying.speech, seconds=saying.seconds)
                for audio in saying.sound:
                    waited = time.perf_counter() - started if started is not None else None
                    self.post(_Sound(clip, audio, False, say.hold, waited))
                    started = None
                    if say.reply < self._newest_reply:  # interrupted meanwhile
                        return None
            except Exception as error:  # a reply that misses the end of a piece would never end
                log.exception("a piece could not be said")
                self.post(Failed("voice", False, repr(error)))
            return _Sound(clip, np.zeros(0, np.float32), True, say.hold)

        self._speaking.do(task)

    @property
    def _may_rehearse(self) -> bool:
        """There is a saying left to make, the voice has nothing to do and nobody speaks."""
        if not self._to_rehearse or "voice" not in self._loaded or self._speaking.busy:
            return False
        talking = self._dictation is not None or (self._listener is not None and self._listener.open)
        return not talking and self._mixer.reply is None

    def _rehearse(self) -> None:
        """One at a time, so that what is asked for never waits behind more than one of them."""
        config = self._config
        if config is None or not self._may_rehearse:
            return
        saying = self._to_rehearse.popleft()
        self._speaking.do(lambda voice: voice.rehearse(saying.text, config.language, saying.mood))

    def _spoken(self) -> None:
        """Tells the companion what just started or ended at the loudspeaker."""
        for news in self._mixer.news():
            at = self._playback.time_of(news.position) if self._playback is not None else self._clock()
            if news.clip is not None:
                clip = news.clip
                self._send(
                    SpeechTrack(
                        clip.reply, clip.piece, clip.text, at, clip.seconds, clip.speech.words, clip.speech.encoded()
                    )
                )
            else:
                self._send(SpeechEnded(news.reply, "finished", at))
                self._tell_echo()

    def _tell_echo(self) -> None:
        if self._front is None or self._front.meter is None:
            return
        found, self._front.meter = self._front.meter.result(), None
        if found is not None:
            self._send(EchoProbeResult(*found))

    # --- the sound card ------------------------------------------------------------------------

    def _open_sound(self) -> None:
        """Everything again: other devices, or other settings."""
        speaks = self._activity == "live" or self._playback is not None  # or it was opened for one reply
        self._close_sound()
        config = self._config
        if config is None:
            return
        self._defaults = self._defaults or DefaultDevices()
        self._endpoints = self._defaults.current()
        try:
            self._card = self._cards()
        except DeviceError as error:
            self._complain(Fault("microphone_missing", str(error)))
            return
        self._open_ears(self._card, config)
        if speaks:
            self._open_voice()
        self._list_devices()

    def _open_ears(self, card: SoundCard, config: Configure) -> None:
        if self._listener is not None:
            self._listener.close()  # with the clock that heard it
        self._leave_standby()
        self._front = FrontEnd(config.remove_echo)
        self._clip = ClipBuffer()
        self._windows.clear()
        self._woke = None
        if self._detector is not None:
            self._detector.restart()
        try:
            self._microphone = card.open_microphone(config.input_device, self.post)
        except DeviceError as error:
            denied = microphone_access() == "denied"
            none = not card.microphones()
            self._complain(
                Fault(
                    "microphone_denied" if denied else "microphone_missing" if none else "microphone_failed", str(error)
                )
            )
        else:
            self._trouble = None
        if config.remove_echo:
            self._open_loopback(card, config)

    def _open_loopback(self, card: SoundCard, config: Configure) -> None:
        self._loopback_since = self._clock()
        try:
            self._loopback = card.open_loopback(config.output_device, self.post)
            self._loopback_missed = False
        except DeviceError as error:
            if not self._loopback_missed:  # it is tried again and again
                log.warning("no loopback, the echo is not being removed: %s", error)
            self._loopback_missed = True

    def _open_voice(self) -> None:
        self._idle_since = None
        if self._config is None or self._playback is not None:
            return
        try:
            self._card = self._card or self._cards()
            self._playback = self._card.open_loudspeaker(self._config.output_device, self._mixer)
            self._playback.volume = self._config.volume
        except DeviceError as error:
            self._complain(Fault("speaker_failed", str(error)))
            self._playback = SilentPlayback(self._mixer, self._clock)

    def _close_voice(self) -> None:
        self._hush(0)
        if self._playback is not None:
            self._playback.close()
            self._playback = None
        if not self._listening:
            self._close_sound()

    def _rest_voice(self, now: float) -> None:
        """Closes a loudspeaker that was opened only for one reply."""
        if self._activity == "live" or self._playback is None or self._speaking.busy or self._mixer.reply is not None:
            self._idle_since = None
        elif self._idle_since is None:
            self._idle_since = now
        elif now - self._idle_since > _LEAVE_S:
            self._idle_since = None
            self._close_voice()

    def _complain(self, fault: Fault) -> None:
        """Once: the devices are tried again every two seconds."""
        if self._trouble is None or self._trouble.code != fault.code:
            self._trouble = fault
            self._send(fault)

    def _close_ears(self) -> None:
        for stream in (self._microphone, self._loopback):
            if stream is not None:
                stream.close()
        self._microphone = self._loopback = None

    def _close_sound(self) -> None:
        self._close_ears()
        if self._playback is not None:
            self._playback.close()
            self._playback = None
        if self._card is not None:
            self._card.close()
            self._card = None

    def _list_devices(self) -> None:
        card = self._card
        borrowed = card is None
        try:
            card = card or self._cards()
        except DeviceError:
            self._send(DevicesFound())
            return
        microphone, loudspeaker = card.default_names()
        inputs, outputs = card.microphones(), card.loudspeakers()
        config = self._config
        chosen_in = config.input_device if config and config.input_device in inputs else microphone
        chosen_out = config.output_device if config and config.output_device in outputs else loudspeaker
        phones = bool(_HEADPHONES.search(chosen_out))
        self._send(DevicesFound(tuple(inputs), tuple(outputs), chosen_in, chosen_out, phones))
        if borrowed:
            card.close()

    def _housekeeping(self) -> None:
        now = self._clock()
        if self._microphone is not None and now >= self._next_level:
            self._next_level = now + _LEVEL_S
            level = float(np.clip((20 * np.log10(self._loudest + 1e-5) + 60) / 48, 0, 1))
            self._send(Level(round(level, 3), round(self._voice, 3)))
            self._loudest = 0.0
        self._rest_voice(now)
        self._rehearse()
        if self._dictation is not None and self._finish_by is not None and now >= self._finish_by:
            self._dictation.stop()
            self._check_dictation()
        if self._listening and now >= self._next_check:
            self._next_check = now + _CHECK_DEVICES_S
            self._check_devices()
        if now >= self._next_load:
            self._next_load = now + _REPORT_LOAD_S
            before, self._cpu_before = self._cpu_before, (now, time.process_time())
            share = (self._cpu_before[1] - before[1]) / max(0.001, now - before[0])
            self._send(Load(round(share * 100, 1), memory_mb()))

    def _check_devices(self) -> None:
        """Plugged, unplugged, or taken by another program."""
        streams = [stream for stream in (self._microphone, self._playback) if stream is not None]
        changed = self._defaults is not None and self._defaults.current() != self._endpoints
        if self._loopback is not None and not self._loopback.alive:
            log.info("the sound of the computer does not come any more")
            self._loopback.close()
            self._loopback = None
            changed = changed or self._clock() - self._loopback_since > _LASTED_S
        if changed or self._card is None or not all(stream.alive for stream in streams):
            log.info("opening the sound devices again (%s)", "changed" if changed else "stopped")
            self._open_sound()
        elif self._microphone is None and self._config is not None:
            if self._loopback is not None:
                self._loopback.close()
                self._loopback = None
            self._open_ears(self._card, self._config)
        elif isinstance(self._playback, SilentPlayback) and self._mixer.reply is None:
            self._playback = None
            self._open_voice()
        card, config, deaf = self._card, self._config, self._loopback is None and self._microphone is not None
        if deaf and card and config and config.remove_echo and self._clock() - self._loopback_since > _LASTED_S:
            self._open_loopback(card, config)


def _changed(before: Configure | None, after: Configure, *names: str) -> bool:
    return before is None or any(getattr(before, name) != getattr(after, name) for name in names)


def _nothing(*_results: object) -> None:
    """For tasks that only warm a model up."""


def memory_mb() -> int:
    """Private memory of this process."""
    import sys

    if sys.platform != "win32":
        return 0
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("PageFaultCount", wintypes.DWORD),
            *[
                (name, ctypes.c_size_t)
                for name in (
                    "PeakWorkingSetSize",
                    "WorkingSetSize",
                    "QuotaPeakPagedPoolUsage",
                    "QuotaPagedPoolUsage",
                    "QuotaPeakNonPagedPoolUsage",
                    "QuotaNonPagedPoolUsage",
                    "PagefileUsage",
                    "PeakPagefileUsage",
                )
            ],
        ]

    counters = Counters()
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), ctypes.sizeof(counters))
    return int(counters.PagefileUsage // (1024 * 1024))
