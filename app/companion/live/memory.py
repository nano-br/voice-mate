"""What the companion remembers of earlier conversations. Kept on this computer only.

No model is asked for it: it is the notes the talker already took and the last words of the
conversation, short enough to be read before the first word of the next one.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Final

log = logging.getLogger(__name__)

KEPT: Final = 5  # conversations
_NOTES: Final = 10  # of each one
_SAID: Final = 500  # characters of its end
_LINE: Final = 120  # characters of a note
_TOLD: Final = 2000  # characters of all of it, so that the first word is not later


@dataclass(frozen=True)
class Talk:
    started: str  # ISO date and time, and what tells one conversation from another
    notes: list[str]
    said: str


class Memory:
    def __init__(self, path: Path) -> None:
        self._path = path

    def talks(self) -> list[Talk]:
        """Oldest first."""
        try:
            kept = json.loads(self._path.read_text(encoding="utf-8"))
            return [
                Talk(str(talk["started"]), [str(note) for note in talk["notes"]], str(talk["said"])) for talk in kept
            ]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, TypeError, KeyError) as error:
            log.warning("cannot read what was remembered: %s", error)
            return []

    def keep(self, started: str, notes: Sequence[str], said: str) -> None:
        """Keeps a conversation as it stands; keeping it again takes the place of what was kept."""
        talks = [talk for talk in self.talks() if talk.started != started]
        talks.append(Talk(started, [note[:_LINE] for note in notes[-_NOTES:]], said[-_SAID:]))
        self._write(talks[-KEPT:])

    def drop(self, started: str) -> None:
        talks = self.talks()
        if any(talk.started == started for talk in talks):
            self._write([talk for talk in talks if talk.started != started])

    def forget(self) -> None:
        self._path.unlink(missing_ok=True)

    def told(self, but: str) -> str:
        """For the talker: the newest ones that fit, without the conversation `but`."""
        parts: list[str] = []
        room = _TOLD
        for talk in reversed(self.talks()):
            if talk.started == but:
                continue
            part = "\n".join([day(talk.started), *(f"- {note}" for note in talk.notes), "How it ended:", talk.said])
            if len(part) > room:
                break
            room -= len(part)
            parts.insert(0, part)
        return "\n\n".join(parts)

    def _write(self, talks: Sequence[Talk]) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            data = json.dumps([asdict(talk) for talk in talks], ensure_ascii=False)
            self._path.write_text(data, encoding="utf-8")
        except OSError as error:
            log.warning("cannot keep the conversation: %s", error)


def day(started: str) -> str:
    try:
        return datetime.fromisoformat(started).strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return started
