"""The notes the talker takes while the person is still speaking (prompts.py has the format)."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

_CHANGE = re.compile(r"=\s*(\d+)\s*[:.)]?\s*(.+)")
_REMOVE = re.compile(r"-\s*(\d+)\s*$")


@dataclass(frozen=True)
class Note:
    id: int
    text: str
    before: str = ""  # what it said until it was corrected


class Notebook:
    """The talker counts its own notes: 1, 2, 3... in the order it made them, the removed ones too.
    `Note.id` is ours and never changes; what the talker calls each note is kept apart."""

    def __init__(self) -> None:
        self._notes: dict[int, Note] = {}
        self._numbers: list[int] = []  # the id of the talker's note 1, 2, 3...
        self._made = 0

    @property
    def notes(self) -> tuple[Note, ...]:
        return tuple(self._notes.values())

    def write(self, text: str) -> None:
        """Applies the talker's lines."""
        for line in text.splitlines():
            self._line(line.strip())

    def remove(self, note: int) -> bool:
        """By hand, in the window. True when there was one."""
        return self._notes.pop(note, None) is not None

    def clear(self) -> None:
        self._notes.clear()
        self._numbers.clear()

    def tell(self) -> str:
        """The whole list for the talker, which counts from it from now on."""
        self._numbers = list(self._notes)
        return "\n".join(f"{number}. {note.text}" for number, note in enumerate(self._notes.values(), 1))

    def _line(self, line: str) -> None:
        if line.startswith("+") and line[1:].strip():
            text = line[1:].strip()
            number = next((note.id for note in self._notes.values() if note.text.casefold() == text.casefold()), 0)
            if not number:
                number = self._made = self._made + 1
                self._notes[number] = Note(number, text)
            self._numbers.append(number)
        elif change := _CHANGE.match(line):
            self._change(int(change[1]), change[2].strip())
        elif remove := _REMOVE.match(line):
            if (number := int(remove[1])) in range(1, len(self._numbers) + 1):
                self.remove(self._numbers[number - 1])

    def _change(self, number: int, text: str) -> None:
        if number not in range(1, len(self._numbers) + 1):
            return
        note = self._notes.get(self._numbers[number - 1])
        if note is not None and note.text != text:
            self._notes[note.id] = replace(note, text=text, before=note.text)
