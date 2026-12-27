"""From the talker's stream of text to what is spoken, shown and done.

The answer arrives a few letters at a time. It is cut into pieces a voice can say on their own, the
first one as early as possible, because the person is waiting for it: mostly it is a word whose sound
is ready (openers.py). The tags the talker writes (prompts.py) never reach the voice: tasks, notes and
moods come out as their own events.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final, Literal, cast, get_args

from app.companion.live.openers import opener_of
from app.protocol.live import Mood

_MOODS: Final[tuple[Mood, ...]] = get_args(Mood)

_ENDS: Final = ".!?…。！？"
_PAUSES: Final = ",;:，；：、"
_CLOSERS: Final = "\"'”’»)]"
_EARLY: Final = 6  # letters of a piece somebody waits for: it may already end at a comma
_LONG: Final = 180  # a piece longer than this is cut at its last comma, or at a space
_TITLES: Final = frozenset("sr sra srta dr dra prof profa mr mrs ms st jr ud etc ex nº no vs г".split())
_TAG = re.compile(r"</?([a-zA-Z]+)(?:\s+(\d+))?\s*/?>")
_LONGEST_TAG: Final = 24
_MARKS = re.compile(r"[*_`#~|<>\[\]{}]+")
_LINKS = re.compile(r"https?://\S+")
_PICTURES = re.compile("[\U0001f000-\U0001faff\u2600-\u27bf\ufe0f\u200d\u2190-\u21ff\u2b00-\u2bff]+")


@dataclass(frozen=True)
class Piece:
    """Something to say, and the mood it is said in ("" = as before)."""

    text: str
    mood: Mood = ""
    opens: bool = False  # only the word before the answer: it tells nothing yet


@dataclass(frozen=True)
class TaskAsked:
    request: str


@dataclass(frozen=True)
class NotesWritten:
    """Lines for the notebook (notes.py)."""

    text: str


@dataclass(frozen=True)
class Decided:
    """What the person answered to a task that asked for permission."""

    task: int
    allowed: bool


@dataclass(frozen=True)
class SettingAsked:
    """A change of a setting of VoiceMate. `key` "undo": back to how it was before the last one."""

    key: str
    value: str = ""


@dataclass(frozen=True)
class Kept:
    """A rule for from now on, to keep or to drop."""

    text: str
    forget: bool = False


@dataclass(frozen=True)
class Goodbye:
    """The person is done: after these words the conversation rests."""


Part = Piece | TaskAsked | NotesWritten | Decided | SettingAsked | Kept | Goodbye


class ReplyReader:
    """Fed with the stream; every call returns the parts that are complete. `openers`: the first words that are a
    piece on their own, because their sound is ready."""

    def __init__(self, openers: Sequence[str] = ()) -> None:
        self._raw = ""  # not looked at yet: it may end in the middle of a tag
        self._speech = ""
        self._inside: Literal["", "task", "note", "set", "keep", "forget"] = ""
        self._mood: Mood = ""
        self._openers = openers  # until something was said
        self._hurry = True  # somebody waits for the next piece

    def push(self, text: str) -> list[Part]:
        self._raw += text
        return self._read(last=False)

    def finish(self, *, whole: bool = True) -> list[Part]:
        """`whole`: the talker ended by itself, and only forgot to close the last tag."""
        parts = self._read(last=True)
        if whole and self._inside and self._raw.strip():  # half a task may be the opposite of it
            parts.append(self._block(self._raw))
        self._raw = ""
        return parts

    def _read(self, last: bool) -> list[Part]:
        parts: list[Part] = []
        while True:
            if self._inside:
                end = self._raw.find(f"</{self._inside}>")
                if end < 0:
                    break
                parts.append(self._block(self._raw[:end]))
                self._raw = self._raw[end + len(self._inside) + 3 :]
                self._inside = ""
                continue
            start = self._raw.find("<")
            if start < 0:
                self._speech, self._raw = self._speech + self._raw, ""
                break
            self._speech, self._raw = self._speech + self._raw[:start], self._raw[start:]
            tag = _TAG.match(self._raw)
            if tag is None:
                if ">" not in self._raw[:_LONGEST_TAG] and len(self._raw) < _LONGEST_TAG and not last:
                    break  # the rest of the tag is on its way
                self._raw = self._raw[1:]
                continue
            self._raw = self._raw[tag.end() :]
            self._open(tag.group(1).lower(), int(tag.group(2) or 0), parts)
        parts += self._say(last)
        return parts

    def _open(self, name: str, number: int, parts: list[Part]) -> None:
        if name in ("task", "note", "set", "keep", "forget"):
            parts += self._say(last=True)  # what came before is complete
            self._inside = cast("Literal['task', 'note', 'set', 'keep', 'forget']", name)
        if name == "bye":
            parts += [*self._say(last=True), Goodbye()]
        if name in ("allow", "deny") and number:
            parts += [*self._say(last=True), Decided(number, name == "allow")]
        for mood in _MOODS:
            if mood == name:
                parts += self._say(last=True)
                self._mood = mood

    def _block(self, text: str) -> Part:
        if self._inside in ("keep", "forget"):
            return Kept(" ".join(text.split()), self._inside == "forget")
        if self._inside == "set":
            key, equals, value = " ".join(text.split()).partition("=")
            return SettingAsked(key.strip(), value.strip() if equals else "")
        return TaskAsked(" ".join(text.split())) if self._inside == "task" else NotesWritten(text)

    def _say(self, last: bool) -> list[Part]:
        parts: list[Part] = []
        while (cut := self._cut()) or (last and self._speech.strip()):
            piece, self._speech = self._speech[: cut or None], self._speech[cut or len(self._speech) :]
            text = speakable(piece)
            if text:
                self._hurry = text in self._openers  # it only gains the time to make the next one
                parts.append(Piece(text, self._mood, opens=self._hurry))
                self._openers = ()
                self._mood = ""
        return parts

    def _cut(self) -> int:
        """Where the next piece ends; 0 when it is not complete yet."""
        text = self._speech
        if opener := opener_of(text, self._openers):
            return opener
        comma = space = 0
        for index, char in enumerate(text[:-1]):
            follows = text[index + 1]
            if char == "\n" and text[:index].strip():
                return index + 1
            if char in _ENDS:
                end = index + 1
                while end < len(text) and text[end] in _ENDS + _CLOSERS:
                    end += 1
                if end == len(text):
                    return 0  # "..." may go on
                if (text[end].isspace() or char in "。！？") and not _abbreviated(text[: index + 1]):
                    return end
            elif char in _PAUSES and (follows.isspace() or char in "，；：、"):
                comma = index + 1
                if self._hurry and len(text[:index].strip()) >= _EARLY:
                    return comma
            elif char.isspace():
                space = index + 1
            if index >= _LONG:
                return comma or space or index
        return 0


def _abbreviated(text: str) -> bool:
    word = text.rstrip(_ENDS).rsplit(None, 1)
    return bool(word) and text.endswith(".") and word[-1].lower() in _TITLES


def speakable(text: str) -> str:
    """Without what a voice cannot say: marks of formatting, links and pictures."""
    plain = _PICTURES.sub("", _MARKS.sub("", _LINKS.sub("", text)))
    plain = " ".join(plain.replace("\u2014", ", ").replace("\u2013", ", ").split()).replace(" ,", ",")
    return plain if any(char.isalnum() for char in plain) else ""
