"""Follows a reply with the clock: the mouth, the word being said and how loud it is.

The engine tells when the first sample of every piece leaves the loudspeaker (`SpeechTrack.at`), in
the clock both processes share, so nothing has to be sent while it plays.
"""

from __future__ import annotations

import base64
import re
import time
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Final

from app.companion.ui.live.fox.acting import Mouth
from app.protocol.live import MOUTH_CHANNELS, MOUTH_RATE, SpeechEnded, SpeechTrack, WordTime

LEAD_S: Final = 0.045  # what is drawn now is seen a little later
# And no part of a mouth is at once where it has to be (`acting._FLESH`): each one sets off that much earlier.
_AHEAD_S: Final = (0.035, 0.060, 0.060, 0.030, 0.030, 0.030)
_LETTER_S: Final = 1 / 14.5  # of a sentence without sound
_SYLLABLE_S: Final = 1 / 4.5  # where one sign writes all of it
_SIGNS: Final = "\u3400-\u9fff"
_SPOKEN: Final = re.compile(rf"[{_SIGNS}][^\w\s]*|[^\s{_SIGNS}]+")  # what is said at once


@dataclass(frozen=True)
class Caption:
    """The piece that is being said, and how many of its characters were."""

    text: str = ""
    said: int = 0
    reply: int = 0
    piece: int = 0


class SpeechFollower:
    def __init__(self, clock: Callable[[], float] = time.perf_counter) -> None:
        self._clock = clock
        self._tracks: list[tuple[SpeechTrack, bytes]] = []
        self._ends = float("inf")  # when the reply was cut

    def add(self, track: SpeechTrack) -> None:
        if self._tracks and self._tracks[0][0].reply != track.reply:
            self._tracks.clear()
        self._ends = float("inf")
        self._tracks.append((track, base64.b64decode(track.mouth)))

    def end(self, event: SpeechEnded) -> None:
        if self._tracks and self._tracks[0][0].reply == event.reply and event.how != "finished":
            self._ends = event.at

    def forget(self) -> None:
        self._tracks.clear()

    @property
    def speaking(self) -> bool:
        return self._playing(self._now()) is not None

    def mouth(self) -> Mouth:
        now = self._now()
        opened, wide, rounded, tongue, teeth, pressed = (
            self._part(channel, now + ahead) for channel, ahead in enumerate(_AHEAD_S)
        )
        return (opened, wide, rounded, tongue, teeth, pressed)

    def caption(self) -> Caption:
        """Stays on the last piece when the reply is over, with the words that were heard."""
        now = min(self._now(), self._ends)
        current: SpeechTrack | None = None
        for track, _frames in self._tracks:
            if current is None or track.at <= now:
                current = track
        if current is None:
            return Caption()
        if now >= current.at + current.seconds:
            said = len(current.text)
        else:
            said = max((word.last for word in current.words if current.at + word.start <= now), default=0)
        return Caption(current.text, said, current.reply, current.piece)

    def _part(self, channel: int, now: float) -> float:
        playing = self._playing(now)
        if playing is None:
            return 0.0
        track, frames = playing
        at = (now - track.at) * MOUTH_RATE
        a, b = (
            frames[i * MOUTH_CHANNELS + channel] if (i + 1) * MOUTH_CHANNELS <= len(frames) else 0
            for i in (int(at), int(at) + 1)
        )
        return (a + (b - a) * (at - int(at))) / 255

    def _now(self) -> float:
        return self._clock() + LEAD_S

    def _playing(self, now: float) -> tuple[SpeechTrack, bytes] | None:
        if now >= self._ends:
            return None
        for track, frames in reversed(self._tracks):
            if track.at <= now:
                return (track, frames) if now < track.at + track.seconds else None
        return None


# open, wide, round, tongue, teeth, pressed
_SHAPES: Final[Mapping[str, tuple[float, ...]]] = {
    "aая": (0.85, 0.35, 0.0, 0.1, 0.0, 0.0),
    "eеэ": (0.55, 0.65, 0.0, 0.2, 0.1, 0.0),
    "iиы": (0.35, 0.85, 0.0, 0.2, 0.2, 0.0),
    "oо": (0.65, 0.0, 0.75, 0.1, 0.0, 0.0),
    "uую": (0.35, 0.0, 0.95, 0.0, 0.0, 0.0),
    "mbpмбп": (0.0, 0.0, 0.1, 0.0, 0.0, 1.0),
    "fvфв": (0.15, 0.1, 0.0, 0.0, 1.0, 0.0),
    "ldtnлдтн": (0.30, 0.25, 0.0, 0.9, 0.1, 0.0),
}
_VOWELS: Final = tuple(_SHAPES.values())[:5]
_OTHER: Final = (0.25, 0.3, 0.1, 0.1, 0.2, 0.0)
_CLOSED: Final = (0.0,) * 6


def _shapes(letter: str) -> list[tuple[float, tuple[float, ...]]]:
    """How the mouth is for a letter, and for how long."""
    plain = unicodedata.normalize("NFD", letter)[0]  # "ã" opens the mouth like "a"
    if re.match(f"[{_SIGNS}]", plain):  # its sound is not known here, but every one has a vowel
        return [(_SYLLABLE_S * 0.3, _OTHER), (_SYLLABLE_S * 0.7, _VOWELS[ord(plain) % len(_VOWELS)])]
    known = (shape for letters, shape in _SHAPES.items() if plain in letters)
    return [(_LETTER_S, next(known, _OTHER if plain.isalpha() else _CLOSED))]


def mime(text: str, at: float, reply: int, piece: int = 0) -> SpeechTrack:
    """The mouth and the words of a sentence that has no sound."""
    starts, goals = [0.0], list[tuple[float, tuple[float, ...]]]()  # of the letters; when each shape is over
    for letter in text.lower() if len(text.lower()) == len(text) else text:
        for lasts, shape in _shapes(letter):
            goals.append(((goals[-1][0] if goals else 0.0) + lasts, shape))
        starts.append(goals[-1][0])
    seconds = starts[-1] + 0.25
    words = [
        WordTime(starts[found.start()], starts[found.end()], found.start(), found.end())
        for found in _SPOKEN.finditer(text)
    ]
    frames = bytearray()
    now = list(_CLOSED)
    for frame in range(round(seconds * MOUTH_RATE)):
        while goals and goals[0][0] <= frame / MOUTH_RATE:
            goals.pop(0)
        now = [a + (b - a) * 0.42 for a, b in zip(now, goals[0][1] if goals else _CLOSED, strict=True)]
        frames += bytes(round(255 * max(0.0, min(1.0, x))) for x in now)
    return SpeechTrack(reply, piece, text, at, seconds, tuple(words), base64.b64encode(bytes(frames)).decode())
