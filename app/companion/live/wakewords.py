"""The phrases that call the assistant: keeping them, and recording a new one take by take.

What is kept of a take is a fingerprint of its sound (app/light/wake), not the recording.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import time
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Final, Literal

from app.companion.pending_store import retry_while_shared
from app.protocol.live import Enroll, Message, Take, TakeVerdict, WakePhrase

log = logging.getLogger(__name__)

TAKES: Final = 4  # with three it already knows how much the person varies
_VERSION: Final = 1

RecordingPhase = Literal[
    "closed",
    "opening",  # the microphone
    "listening",  # say it now
    "paused",  # nothing was heard: waits for `listen`
    "complete",  # waits for `save`
]


@dataclass(frozen=True)
class RecordingView:
    phase: RecordingPhase = "closed"
    takes: int = 0
    needed: int = TAKES
    verdict: TakeVerdict | Literal[""] = ""  # of the last take
    heard: str = ""  # what was understood in it
    name: str = ""  # suggested: what was understood most often
    unsaved: bool = False  # it is complete, and could not be written: `save` again


class PhraseBook:
    """The file with the phrases, which take a while to record: they are never lost. A broken file is
    set aside, and one that cannot be read now is not written over. Changes raise `OSError`, and then
    nothing has changed."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._phrases: list[WakePhrase] | None = None  # None: the file is there, and cannot be read yet
        try:
            self._phrases = self._load()
        except OSError as error:
            log.warning("cannot read the wake phrases now: %s", error)

    @property
    def phrases(self) -> tuple[WakePhrase, ...]:
        with contextlib.suppress(OSError):  # still in use by somebody else
            return tuple(self._known())
        return ()

    def add(self, phrase: WakePhrase) -> None:
        self._save([*(known for known in self._known() if known.id != phrase.id), phrase])

    def rename(self, phrase: str, name: str) -> None:
        name = " ".join(name.split())
        if name:
            self._save([replace(known, name=name) if known.id == phrase else known for known in self._known()])

    def remove(self, phrase: str) -> None:
        self._save([known for known in self._known() if known.id != phrase])

    def _known(self) -> list[WakePhrase]:
        if self._phrases is None:
            self._phrases = self._load()
        return self._phrases

    def _load(self) -> list[WakePhrase]:
        try:
            body = json.loads(self._path.read_text(encoding="utf-8"))
            return [_phrase(item) for item in body["phrases"]]
        except FileNotFoundError:
            return []
        except (ValueError, KeyError, TypeError) as error:
            aside = self._path.with_name(f"{self._path.name}.broken-{time.strftime('%Y%m%d-%H%M%S')}")
            self._path.rename(aside)
            log.warning("the file with the wake phrases is broken (%s): kept as %s", error, aside.name)
            return []

    def _save(self, phrases: list[WakePhrase]) -> None:
        body = {"version": _VERSION, "phrases": [asdict(phrase) for phrase in phrases]}
        fresh = self._path.with_name(f"{self._path.name}.tmp")
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fresh.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
        retry_while_shared(lambda: os.replace(fresh, self._path))
        self._phrases = phrases


def _phrase(item: dict[str, Any]) -> WakePhrase:
    takes, heard = tuple(map(str, item["takes"])), tuple(map(str, item.get("heard", ())))
    if not takes:
        raise ValueError("a phrase without takes")
    return WakePhrase(str(item["id"]), str(item["name"]), takes, heard, float(item.get("threshold", 0.0)))


class PhraseRecorder:
    """Asks the engine for one take after the other until there are enough good ones."""

    def __init__(self, send: Callable[[Message], None], changed: Callable[[RecordingView], None]) -> None:
        self._send = send
        self._changed = changed
        self.view = RecordingView()
        self._phrase = WakePhrase("", "")

    @property
    def open(self) -> bool:
        return self.view.phase != "closed"

    def prepare(self) -> None:
        """A new phrase. `listen` comes when the microphone is open."""
        self._phrase = WakePhrase(uuid.uuid4().hex[:12], "")
        self._show(RecordingView("opening"))

    def listen(self) -> None:
        """For the next take."""
        self._send(Enroll("start", self._phrase.id, self._phrase.takes))
        self._show(replace(self.view, phase="listening"))

    def take(self, take: Take) -> None:
        if take.phrase != self._phrase.id or self.view.phase != "listening":
            return
        if take.verdict == "good":
            self._phrase = replace(
                self._phrase,
                takes=(*self._phrase.takes, take.take),
                heard=(*self._phrase.heard, take.heard),
                threshold=take.threshold,
            )
        view = replace(
            self.view,
            takes=len(self._phrase.takes),
            verdict=take.verdict,
            heard=take.heard,
            name=_most_heard(self._phrase.heard),
        )
        if view.takes >= TAKES:
            self._show(replace(view, phase="complete"))
        elif take.verdict == "nothing_heard":
            self._show(replace(view, phase="paused"))
        else:
            self._show(view)
            self.listen()

    def save(self, name: str, keep: Callable[[WakePhrase], None]) -> bool:
        """Closes when the finished phrase was kept: until then nobody has to say it all again."""
        if self.view.phase != "complete":
            return False
        try:
            keep(replace(self._phrase, name=" ".join(name.split()) or self.view.name))
        except OSError:
            self._show(replace(self.view, unsaved=True))
            raise
        self._show(RecordingView())
        return True

    def cancel(self) -> None:
        if self.open:
            self._send(Enroll("cancel", self._phrase.id))
            self._show(RecordingView())

    def _show(self, view: RecordingView) -> None:
        self.view = view
        self._changed(view)


def _most_heard(heard: tuple[str, ...]) -> str:
    words = Counter(text.strip(" .,!?¿¡…。！？") for text in heard if text.strip())
    return words.most_common(1)[0][0] if words else ""
