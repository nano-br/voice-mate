"""What goes to the loudspeaker: pieces of a reply one after the other, lowered, held or cut. A piece may
begin to be heard while the rest of its sound is still being made.

`read` runs on the sound card's thread and only copies samples under a short lock. Everything else
runs on the engine's thread, which collects what happened with `news`. Positions are samples at
VOICE_RATE counted from the first `read`; the player turns them into clock time.
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass, field
from typing import Final, Literal

import numpy as np

from app.light.audio.resample import Audio
from app.light.hearing.listener import Playing
from app.light.speaking.lipsync import Speech
from app.light.speaking.synthesizer import VOICE_RATE

LOWERED: Final = 0.18  # -15 dB while someone may be interrupting
_DOWN_S: Final = 0.06
_UP_S: Final = 0.18
_STOP_S: Final = 0.05
_WAIT_S: Final = 0.005  # to be silent, or to go on, where the sound did not come in time
# Silence after a piece, by its last character.
_BREATHS: Final[dict[str, float]] = {",": 0.12, ";": 0.18, ":": 0.2, "…": 0.4}
_BREATH: Final = 0.26


@dataclass(frozen=True)
class Clip:
    """One piece of a reply, as it is known when its first sound is there."""

    reply: int
    piece: int
    text: str
    speech: Speech = field(default_factory=Speech)
    seconds: float = 0.0
    last: bool = False


@dataclass(frozen=True)
class News:
    """`clip` began at `position`, or the whole reply ended there. A clip that had to wait for the rest of its
    sound begins again, as if it had begun later."""

    kind: Literal["began", "finished"]
    reply: int
    position: int
    clip: Clip | None = None


@dataclass
class _Sound:
    """What there is of a clip."""

    clip: Clip
    audio: Audio
    whole: bool
    heard: int = 0  # samples

    @property
    def left(self) -> int:
        """Samples that are ready."""
        return len(self.audio) - self.heard

    @property
    def lasts(self) -> float:
        """Seconds until its end, ready or not."""
        return self.left / VOICE_RATE if self.whole else max(0.0, self.clip.seconds - self.heard / VOICE_RATE)


@dataclass
class _Line:
    """A reply on its way to the loudspeaker."""

    reply: int
    held: bool
    sounds: deque[_Sound] = field(default_factory=deque)
    growing: _Sound | None = None  # the one whose sound is still being made
    complete: bool = False  # its last piece arrived
    said: list[str] = field(default_factory=list)  # pieces already played


class SpeechMixer:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._line: _Line | None = None
        self._now: _Sound | None = None
        self._late = False  # it went silent in the middle of a clip
        self._breath = 0  # silence still owed before the next piece
        self._position = 0
        self._gain = 1.0
        self._wanted = 1.0
        self._news: list[News] = []

    # --- engine side ---------------------------------------------------------------------------

    def add(self, clip: Clip, audio: Audio, *, whole: bool = True, hold: bool = False) -> bool:
        """Queues a piece, or more of the sound of the last one. False if it belongs to a reply that is no longer
        wanted."""
        with self._lock:
            line = self._line
            if line is None or clip.reply > line.reply:
                self._drop()
                line = self._line = _Line(clip.reply, hold)
            elif clip.reply < line.reply:
                return False
            sound = line.growing
            if sound is not None and sound.clip.piece == clip.piece:
                sound.audio = np.concatenate([sound.audio, audio])
                sound.whole = whole
            elif line.complete:
                return False
            else:
                if sound is not None:
                    sound.whole = True  # the voice is already at another one
                sound = _Sound(clip, audio, whole)
                if len(audio) or not whole:
                    line.sounds.append(sound)
                line.complete = clip.last
            line.growing = None if whole else sound
            return True

    def release(self, reply: int) -> None:
        with self._lock:
            if self._line is not None and self._line.reply == reply:
                self._line.held = False

    def lower(self, on: bool) -> None:
        with self._lock:
            if self._wanted != 0.0:  # not while it is being cut
                self._wanted = LOWERED if on else 1.0

    def cut(self) -> tuple[int, str] | None:
        """Stops within 50 ms. The reply that was playing and the words that were heard of it."""
        with self._lock:
            line = self._line
            if line is None:
                return None
            heard = " ".join([*line.said, self._heard_of_clip()]).strip()
            if self._now is None:
                self._drop()
            else:
                self._wanted = 0.0
                line.sounds.clear()
                line.complete = False
            self._line = None
            return line.reply, heard

    def playing(self) -> Playing | None:
        """The reply being spoken; None between replies and while one is held."""
        with self._lock:
            line = self._line
            if line is None or line.held or (self._now is None and not line.said):
                return None
            sounds = [*([self._now] if self._now else []), *line.sounds]
            text = " ".join([*line.said[-1:], *(sound.clip.text for sound in sounds)])
            left = sum(sound.lasts for sound in sounds)
            return Playing(line.reply, text, left, line.complete and text.rstrip().endswith(("?", "？")))

    @property
    def reply(self) -> int | None:
        """The one at the loudspeaker, or waiting for it."""
        line = self._line
        return line.reply if line is not None else None

    def ahead(self) -> float:
        """Seconds of voice ready to be heard."""
        with self._lock:
            sounds = [*([self._now] if self._now else []), *(self._line.sounds if self._line else [])]
            return sum(sound.left for sound in sounds) / VOICE_RATE

    def news(self) -> list[News]:
        with self._lock:
            news, self._news = self._news, []
            return news

    # --- sound card side -----------------------------------------------------------------------

    @property
    def position(self) -> int:
        """Samples read so far."""
        return self._position

    @property
    def busy(self) -> bool:
        """There is something to play, now or as soon as it is synthesized."""
        line = self._line
        return self._now is not None or (line is not None and not line.held)

    def read(self, count: int) -> Audio:
        out = np.zeros(count, np.float32)
        with self._lock:
            done = 0
            while done < count:
                if self._now is None and not self._next(done):
                    break
                if self._breath:
                    step = min(self._breath, count - done)
                    self._breath -= step
                    done += step
                    continue
                sound = self._now
                if sound is None or not (sound.left or sound.whole):  # the rest of it is late
                    break
                if not sound.left:
                    self._finish(sound.clip)
                    continue
                step = min(sound.left, count - done)
                self._play(sound, out[done : done + step], self._position + done)
                done += step
            self._shape(out)
            self._position += count
        return out

    def _play(self, sound: _Sound, out: Audio, position: int) -> None:
        """The next samples of a clip, which is told when it begins and when it goes on after a silence."""
        clip = sound.clip
        if self._late or sound.heard == 0:
            self._news.append(News("began", clip.reply, position - sound.heard, clip))
        out[:] = sound.audio[sound.heard : sound.heard + len(out)]
        sound.heard += len(out)
        ramp = np.linspace(0, 1, min(len(out), int(_WAIT_S * VOICE_RATE)), dtype=np.float32)
        if self._late:
            out[: len(ramp)] *= ramp
            self._late = False
        if not sound.left and not sound.whole:
            out[len(out) - len(ramp) :] *= ramp[::-1]
            self._late = True

    def _next(self, done: int) -> bool:
        line = self._line
        if line is None or line.held:
            return False
        if line.sounds:
            self._now, self._late = line.sounds.popleft(), False
            return True
        if line.complete:
            self._news.append(News("finished", line.reply, self._position + done))
            self._line = None
        return False

    def _finish(self, clip: Clip) -> None:
        self._now = None
        if self._line is not None and self._line.reply == clip.reply:
            self._line.said.append(clip.text)
            more = self._line.sounds or not self._line.complete
            self._breath = int(_BREATHS.get(clip.text.rstrip()[-1:], _BREATH) * VOICE_RATE) if more else 0

    def _shape(self, out: Audio) -> None:
        """Moves the volume to where it is wanted, without clicks."""
        if self._gain == self._wanted:
            if self._gain != 1.0:
                out *= self._gain
        else:
            stopping = self._wanted == 0.0
            span = _STOP_S if stopping else _DOWN_S if self._wanted < self._gain else _UP_S
            step = len(out) / (span * VOICE_RATE)
            target = (
                max(self._wanted, self._gain - step)
                if self._wanted < self._gain
                else min(self._wanted, self._gain + step)
            )
            out *= np.linspace(self._gain, target, len(out), dtype=np.float32)
            self._gain = target
        if self._wanted == 0.0 and self._gain == 0.0:
            self._now, self._breath = None, 0
            self._gain = self._wanted = 1.0

    def _drop(self) -> None:
        self._line, self._now, self._breath = None, None, 0
        if self._wanted == 0.0:
            self._gain = self._wanted = 1.0

    def _heard_of_clip(self) -> str:
        """The words of the current piece that had begun."""
        if self._now is None:
            return ""
        clip, at = self._now.clip, self._now.heard / VOICE_RATE
        begun = [word for word in clip.speech.words if word.start < at - 0.08]
        return clip.text[: begun[-1].last] if begun else ""
