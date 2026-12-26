"""What is said between two presses of the keys, from the light engine to whoever asked for it.

Every dictation has one end, whatever happens to the microphone, the models or the engine: what was
understood of it, or why there is nothing.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from app.companion.live.contract import DictationLost, DictationNews, DictationPhase, DictationView, LostBecause
from app.protocol.live import (
    Dictate,
    DictationEnded,
    DictationOpened,
    DictationText,
    Fault,
    Message,
    Stage,
)

log = logging.getLogger(__name__)

OPENING_S: Final = 30.0  # a driver that hangs, more than this is not a slow one
WRITING_S: Final = 90.0


@dataclass
class _Dictation:
    number: int
    begun: float
    phase: DictationPhase = "opening"
    since: float = 0.0  # when this phase began
    text: str = ""
    stable: int = 0
    why: LostBecause = "engine"  # some of it is missing, if something went wrong
    detail: str = ""  # what went wrong


class Dictations:
    """On the thread of the service. There may be two: the new one listens while the last words of
    the one before are still being read."""

    def __init__(
        self,
        send: Callable[[Message], None],
        clock: Callable[[], float],
        tell: Callable[[DictationNews], None],
        changed: Callable[[], None],
    ) -> None:
        self._send = send
        self._clock = clock
        self._tell = tell
        self._changed = changed
        self._open: dict[int, _Dictation] = {}

    @property
    def open(self) -> bool:
        return bool(self._open)

    @property
    def view(self) -> DictationView:
        """The newest one."""
        if not self._open:
            return DictationView()
        newest = self._open[max(self._open)]
        return DictationView(newest.phase, newest.text, newest.stable)

    def begin(self, number: int) -> None:
        now = self._clock()
        self._open[number] = _Dictation(number, now, since=now)
        self._send(Dictate(number, "start"))
        self._changed()

    def finish(self, number: int) -> None:
        dictation = self._open.get(number)
        if dictation is not None and dictation.phase != "writing":
            self._enter(dictation, "writing")
            self._send(Dictate(number, "finish"))
            self._changed()

    def cancel(self, number: int) -> None:
        """Nothing is told about it any more."""
        if self._open.pop(number, None) is not None:
            self._send(Dictate(number, "cancel"))
            self._changed()

    def engine_event(self, event: Message) -> None:
        match event:
            case DictationOpened() if dictation := self._open.get(event.dictation):
                if dictation.phase == "opening":
                    self._enter(dictation, "listening")
                self._tell(event)
            case DictationText() if dictation := self._open.get(event.dictation):
                dictation.text, dictation.stable = event.text, event.stable
            case DictationEnded() if dictation := self._open.get(event.dictation):
                self._end(dictation, event)
            case Fault(code="microphone_missing" | "microphone_denied" | "microphone_failed"):
                for dictation in list(self._open.values()):
                    if dictation.phase != "writing":
                        dictation.why, dictation.detail = "microphone", f"{event.code}: {event.detail}"
                        self.finish(dictation.number)
                return
            case Fault(code="recognition_failed"):
                self._blame_the_engine(event.detail)
                return
            case Stage(stage="failed") if not event.able("understand"):
                self._blame_the_engine(event.detail)
                return
            case _:
                return
        self._changed()

    def _blame_the_engine(self, detail: str) -> None:
        for dictation in self._open.values():
            dictation.detail = dictation.detail or detail or "the recognizer failed"

    def engine_died(self) -> None:
        """Or did not even start. What was understood until then is all there is."""
        for dictation in list(self._open.values()):
            dictation.detail = dictation.detail or "the light engine ended"
            self._give_up(dictation)

    def tick(self) -> None:
        now = self._clock()
        for dictation in list(self._open.values()):
            waited = now - dictation.since
            if dictation.phase == "opening" and waited > OPENING_S:
                dictation.why, dictation.detail = "microphone", "it did not open in time"
            elif dictation.phase == "writing" and waited > WRITING_S:
                dictation.detail = dictation.detail or "the last words were not read in time"
            else:
                continue
            self._send(Dictate(dictation.number, "cancel"))
            self._give_up(dictation)

    def _enter(self, dictation: _Dictation, phase: DictationPhase) -> None:
        dictation.phase, dictation.since = phase, self._clock()

    def _give_up(self, dictation: _Dictation) -> None:
        self._end(dictation, DictationEnded(dictation.number, dictation.text, self._clock() - dictation.begun))
        self._changed()

    def _end(self, dictation: _Dictation, ended: DictationEnded) -> None:
        del self._open[dictation.number]
        if not dictation.detail:
            self._tell(ended)
            return
        log.warning("dictation %d: %s", dictation.number, dictation.detail)
        self._tell(DictationLost(dictation.number, dictation.why, dictation.detail, ended.text))
