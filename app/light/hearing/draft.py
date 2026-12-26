"""The text of something that is still being said.

Its open end is decoded again and again, from `segment` on. A sentence is certain when something
came after it and two decodes in a row agree on it; once the open end gets long it is cut there, so
decoding it again stays cheap.

A recognizer sometimes leaves seconds of speech out, mostly after a pause in the middle of a
sentence. The draft knows where the voice was. What was heard there before stays; when nothing was,
the open end begins there from now on, because what is skipped inside of a clip comes out when a
clip begins with it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final

from app.light.audio.clip import RATE
from app.light.hearing.recognizer import Transcript
from app.light.hearing.text import common_words, fold, is_finished, phrase_words, sentences


def samples(seconds: float) -> int:
    return int(seconds * RATE)


CUT_AFTER: Final = samples(6.0)  # an open end this long is cut at its last certain sentence
CUT_ANYWAY: Final = samples(14.0)  # and this long, at any other sentence, or at its longest breath
_LEFT_OUT: Final = samples(0.8)  # this much voice without a word: the recognizer skipped it
_BESIDE: Final = samples(0.08)  # a word begins a little before the recognizer says


@dataclass(frozen=True)
class Placed:
    """A word and where it begins, in the time of the clip."""

    text: str
    at: int

    @property
    def length(self) -> int:
        """How long it takes to say, more or less. Digits are longer than they look."""
        digits = sum(char.isdigit() for char in self.text)
        return samples(0.35 + 0.08 * len(self.text) + 0.4 * digits)


class Draft:
    def __init__(self, start: int, lead: tuple[str, ...] = ()) -> None:
        """`lead`: spellings of the wake phrase it begins with."""
        self.segment = start  # where the audio still being decoded begins
        self.reached = 0  # how far the last decode went: two may come back in the wrong order
        self.stable = 0  # characters of `text` that will not change
        self.changed = False  # by the last decode
        self.again = False  # it skipped part of the speech: decode once more, from `segment` on
        self.lead = lead
        self._voice: list[tuple[int, int]] = []  # where someone spoke, in the open segment
        self._gave_up = 0  # until here, voice without words is a noise
        self._settled: list[str] = []  # text of the segments already cut
        self._unfinished = ""  # the last sentence of it, when it goes on in the open segment
        self._next = ""  # how the word after the cut was spelled then, if it was heard
        self._words: tuple[Placed, ...] = ()  # of the open segment
        self._certain = 0  # sentences already told, since the last cut

    @property
    def text(self) -> str:
        return joined([*self._settled, self._current]).strip()

    @property
    def _current(self) -> str:
        return joined([word.text for word in self._words])

    def spoke(self, start: int, end: int) -> None:
        """Someone spoke here. Called with every window of a run of speech, it grows with it."""
        if self._voice and self._voice[-1][0] == start:
            self._voice[-1] = (start, end)
        else:
            self._voice.append((start, end))

    def read(self, start: int, end: int, transcript: Transcript) -> list[str]:
        """A decode of [start, end) came back. The sentences that became certain with it."""
        self.reached = end
        words = tuple(Placed(word.text, start + samples(word.start)) for word in transcript.words)
        if start < self.segment:  # it was cut while this one was being decoded
            words = tuple(word for word in words if word.at >= self.segment - _BESIDE)
        begin = self.segment
        if self.lead and not self._settled:
            named = max(phrase_words(phrase, [word.text for word in words]) for phrase in self.lead)
            if named:
                begin = words[named - 1].at + words[named - 1].length
                words = _capitalized(words[named:])
        elif self._unfinished:
            words = self._go_on(words)
        before, self._words = self._current, self._with_what_was_left_out(words, begin, end)
        current, settled = self._current, joined(self._settled)
        self.changed = before != current
        self.stable = min(len(self.text), len(settled) + bool(settled) + common_words(before, current))
        certain = self._sentences(before)
        self.again = False
        return [*certain, *(self._skip_to_the_unread(begin, end) or self._cut(end))]

    def _go_on(self, words: tuple[Placed, ...]) -> tuple[Placed, ...]:
        """To the recognizer every clip begins a sentence; this one is in the middle of it."""
        if not words:
            return words
        first, before = words[0].text, self._next
        if before and fold(first) == fold(before):
            first = before
        elif not before or (before[0].islower() and fold(first)[:1] == fold(before)[:1]):
            first = first if first.split("'")[0] == "I" else first[0].lower() + first[1:]
        return (replace(words[0], text=first), *words[1:])

    # --- what the recognizer left out ----------------------------------------------------------

    def _with_what_was_left_out(self, words: tuple[Placed, ...], begin: int, end: int) -> tuple[Placed, ...]:
        found: list[Placed] = []
        for index in range(len(words) + 1):
            low, high = _between(words, index, begin, end)
            if self._spoken_in(low, high) >= _LEFT_OUT:
                neighbours = {fold(word.text) for word in words[max(0, index - 1) : index + 1]}
                heard = [word for word in self._words if low <= word.at < high - _BESIDE]
                while heard and fold(heard[0].text) in neighbours:
                    del heard[0]
                while heard and fold(heard[-1].text) in neighbours:
                    del heard[-1]
                found.extend(heard)
            found.extend(words[index : index + 1])
        return tuple(found)

    def _skip_to_the_unread(self, begin: int, end: int) -> list[str]:
        """Cuts before voice without any word, so that the next decode begins with it."""
        words = self._words
        for index in range(len(words) + 1):
            low, high = _between(words, index, max(begin, self._gave_up), end)
            if self._spoken_in(max(low, self._gave_up), high) < _LEFT_OUT:
                continue
            if index == 0:
                self._gave_up = high  # a clip that began with it says nothing either
                continue
            self.again = True
            pauses = [pair for pair in self._pauses(words[index - 1].at, high) if self._spoken_in(pair[1], high)]
            if pauses:
                return self._settle(index, _middle_of_the_longest(pauses))
            if index > 1:  # no pause in between: the word before it is read again
                return self._settle(index - 1, words[index - 1].at - _BESIDE)
            self.again, self._gave_up = False, high
        return []

    def _spoken_in(self, low: int, high: int) -> int:
        """Samples of voice between the two."""
        return sum(max(0, min(high, end) - max(low, start)) for start, end in self._voice)

    def _pauses(self, low: int, high: int) -> list[tuple[int, int]]:
        silences = [(end, start) for (_, end), (start, _) in zip(self._voice, self._voice[1:], strict=False)]
        return [pair for pair in silences if low <= pair[0] and pair[1] <= high]

    # --- what will not change any more ---------------------------------------------------------

    def _sentences(self, before: str) -> list[str]:
        now = sentences(joined([self._unfinished, self._current]))
        earlier = sentences(joined([self._unfinished, before]))
        certain: list[str] = []
        for index in range(self._certain, len(now) - 1):
            same = index < len(earlier) and fold(now[index]) == fold(earlier[index])
            if not same or not is_finished(now[index]):
                break
            certain.append(now[index])
        self._certain += len(certain)
        return certain

    def _cut(self, end: int) -> list[str]:
        length = end - self.segment
        if length < CUT_AFTER:
            return []
        if not self._words and length >= CUT_ANYWAY:  # a noise taken for a voice, read again and again
            self.segment = end - samples(2.0)
            self._voice = [run for run in self._voice if run[1] > self.segment]
            return []
        parts = sentences(joined([self._unfinished, self._current]))
        done = self._certain
        if not done and length >= CUT_ANYWAY:
            done = max((count for count, part in enumerate(parts[:-1], 1) if is_finished(part)), default=0)
        if done:
            letters = sum(len(_bare(part)) for part in parts[:done]) - len(_bare(self._unfinished))
            count = _words_in(self._words, letters)
            if 0 < count < len(self._words):
                return self._settle(count, self._words[count].at - _BESIDE)
        if length >= CUT_ANYWAY:
            low, high = self.segment + samples(4.0), end - samples(2.0)
            pauses = self._pauses(low, high)
            nearest = min((word.at for word in self._words), key=lambda at: abs(at - high), default=high)
            at = _middle_of_the_longest(pauses) if pauses else nearest
            count = sum(word.at < at for word in self._words)
            if 0 < count < len(self._words):
                return self._settle(count, at)
        return []

    def _settle(self, count: int, at: int) -> list[str]:
        """The first `count` words will not change any more, and what is still decoded begins at `at`.
        The sentences that became certain with it."""
        done, self._words = joined([word.text for word in self._words[:count]]), self._words[count:]
        parts = sentences(joined([self._unfinished, done]))
        told, self._certain = self._certain, 0
        self._settled.append(done)
        self._unfinished = parts.pop() if parts and not is_finished(parts[-1]) else ""
        self._next = self._words[0].text if self._words else ""
        self._voice = [run for run in self._voice if run[1] > at]
        self.segment = at
        return parts[told:]


def joined(parts: list[str]) -> str:
    """With spaces, except between Chinese characters."""
    text = ""
    for part in parts:
        if text and part and not ("\u3000" <= text[-1] <= "\u9fff" and "\u3000" <= part[0] <= "\u9fff"):
            text += " "
        text += part
    return text


def _capitalized(words: tuple[Placed, ...]) -> tuple[Placed, ...]:
    if not words:
        return words
    text = words[0].text
    return (replace(words[0], text=text[:1].upper() + text[1:]), *words[1:])


def _between(words: tuple[Placed, ...], index: int, begin: int, end: int) -> tuple[int, int]:
    """From the end of a word to the beginning of the one at `index`."""
    low = words[index - 1].at + words[index - 1].length if index else begin
    return low, words[index].at if index < len(words) else end


def _middle_of_the_longest(pauses: list[tuple[int, int]]) -> int:
    start, end = max(pauses, key=lambda pair: pair[1] - pair[0])
    return (start + end) // 2


def _bare(text: str) -> str:
    return "".join(text.split())


def _words_in(words: tuple[Placed, ...], characters: int) -> int:
    """How many words these first characters are, spaces aside."""
    count = 0
    for index, word in enumerate(words):
        if count >= characters:
            return index
        count += len(_bare(word.text))
    return len(words)
