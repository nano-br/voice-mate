"""What is said between two presses of a hotkey becomes one text, driven by a written script."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pytest

from app.light.audio.clip import RATE
from app.light.audio.resample import Audio
from app.light.hearing.dictation import KEPT_SILENCE, Dictation, Stretch
from app.light.hearing.recognizer import Transcript, Word
from app.light.hearing.voice import WINDOW
from app.protocol.live import DictationEnded, DictationOpened, DictationText, Message
from light.stage import say


@dataclass
class Desk:
    """Plays a script through a dictation. The audio carries its own time, so a decode knows which
    words are in it even though the silence between them was left out."""

    words: list[Word]
    decode_seconds: float = 0.12
    noise: list[tuple[float, float]] = field(default_factory=list)
    hears: Callable[[list[Word]], list[Word]] = lambda words: words
    broken: bool = False
    events: list[tuple[float, Message]] = field(default_factory=list)
    read: list[tuple[Stretch, Audio]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.now = 0.0
        self._pending: list[tuple[float, Stretch, Transcript | None]] = []
        self.dictation = Dictation(
            7,
            emit=lambda event: self.events.append((self.now, event)),
            submit=self._decode,
            clock=lambda: self.now,
        )

    def _decode(self, stretch: Stretch, audio: Audio) -> None:
        self.read.append((stretch, audio))
        heard = []
        for word in self.words:
            window = np.ceil((word.start * RATE + 1) / WINDOW) * WINDOW
            where = np.flatnonzero(audio == window)
            if len(where) and where[0] / RATE + 0.1 <= len(audio) / RATE:
                heard.append(Word(word.text, where[0] / RATE, where[0] / RATE + word.end - word.start))
        heard = self.hears(heard)
        transcript = None if self.broken else Transcript(" ".join(w.text for w in heard), tuple(heard))
        self._pending.append((self.now + self.decode_seconds, stretch, transcript))

    def run(self, until: float) -> Desk:
        position = round(self.now * RATE)
        while self.now < until:
            position += WINDOW
            self.now = position / RATE
            middle = self.now - WINDOW / RATE / 2
            loud = any(w.start <= middle < w.end + 0.03 for w in self.words)
            loud = loud or any(start <= middle < end for start, end in self.noise)
            self.dictation.hear(0.95 if loud else 0.02, np.full(WINDOW, position, np.float32))
            self.deliver()
        return self

    def deliver(self) -> None:
        for item in [item for item in self._pending if item[0] <= self.now]:
            self._pending.remove(item)
            self.dictation.deliver(item[1], item[2], self.decode_seconds)

    def finish(self) -> Desk:
        self.dictation.finish()
        return self.run(self.now + 2.0)

    def of[M: Message](self, kind: type[M]) -> list[M]:
        return [event for _, event in self.events if isinstance(event, kind)]

    def when(self, kind: type[Message]) -> float:
        return next(at for at, event in self.events if isinstance(event, kind))

    @property
    def text(self) -> str:
        ended = self.of(DictationEnded)
        assert len(ended) == 1
        return ended[0].text


def test_what_is_said_becomes_one_text() -> None:
    desk = Desk(say("please write to the whole team today.", 0.5)).run(4.0).finish()

    assert desk.text == "please write to the whole team today."
    assert desk.of(DictationOpened) == [DictationOpened(7)]


def test_the_text_is_ready_the_moment_the_person_ends_it() -> None:
    desk = Desk(say("please write to the whole team today.", 0.5)).run(4.0)
    desk.dictation.finish()

    assert desk.when(DictationEnded) == desk.now  # the pause had been read already
    assert desk.of(DictationEnded)[0].wait_ms == 0


def test_the_words_appear_while_the_person_speaks() -> None:
    desk = Desk(say("please write to the whole team about the meeting of tomorrow morning.", 0.5)).run(3.5)

    texts = [event.text for event in desk.of(DictationText)]
    assert texts and texts[-1].startswith("please write to the whole team")
    assert [len(text) for text in texts] == sorted(len(text) for text in texts)
    last = desk.of(DictationText)[-1]
    assert 0 < last.stable <= len(last.text)


def test_a_long_thought_in_the_middle_of_a_sentence_changes_nothing() -> None:
    thoughtful = say("please write to the whole ... ... ... ... ... ... ... ... team today.", 0.5)
    desk = Desk(thoughtful).run(13.0).finish()

    assert desk.text == "please write to the whole team today."
    stretch, audio = desk.read[-1]
    assert stretch.start == 0  # in one piece, so the recognizer sees the whole sentence
    assert len(audio) / RATE < 7 * 0.3 + 2.0  # eight seconds of silence became less than one


def test_silence_is_not_read_again_and_again() -> None:
    desk = Desk(say("please write to the whole team today.", 0.5)).run(4.0)
    before = len(desk.read)
    desk.run(60.0)

    assert len(desk.read) == before


def test_a_word_still_being_said_when_the_keys_are_pressed_is_not_lost() -> None:
    desk = Desk(say("please write to the whole team today.", 0.5)).run(2.4)  # in the middle of "today."
    desk.finish()

    assert desk.text == "please write to the whole team today."


def test_after_the_keys_it_does_not_listen_for_long() -> None:
    desk = Desk(say("please write to the whole team today and also call them.", 0.5)).run(2.0)
    desk.dictation.finish()
    desk.run(2.6)

    assert not desk.dictation.listening
    assert desk.finish().text.startswith("please write to the whole")


def test_nobody_speaks() -> None:
    desk = Desk([]).run(3.0).finish()

    assert desk.text == ""
    assert desk.of(DictationEnded)[0].seconds == pytest.approx(3.0, abs=0.1)
    assert desk.read == []


def test_a_click_is_not_a_text() -> None:
    desk = Desk([], noise=[(1.0, 1.1)]).run(3.0).finish()

    assert desk.text == ""


def test_the_microphone_gave_nothing() -> None:
    desk = Desk([])
    desk.dictation.finish()

    assert desk.of(DictationEnded) == [DictationEnded(7, "", 0.0)]
    assert not desk.of(DictationOpened)


def test_a_long_dictation_is_read_in_short_pieces() -> None:
    sentence = "please write to the whole team about the meeting of tomorrow morning."
    desk = Desk(say(" ".join([sentence] * 12), 0.5)).run(45.0).finish()

    assert desk.text == " ".join([sentence] * 12)
    assert max(len(audio) for _, audio in desk.read) / RATE < 16


def test_a_dictation_that_was_forgotten_ends_by_itself() -> None:
    desk = Desk(say("please write to the whole team today.", 0.5)).run(130.0)

    assert desk.text == "please write to the whole team today."
    assert desk.when(DictationEnded) == pytest.approx(2.6 + 120, abs=0.5)


def test_what_was_read_survives_a_recognizer_that_breaks() -> None:
    desk = Desk(say("please write to the whole team. ... call them.", 0.5)).run(3.2)
    desk.broken = True
    desk.run(5.0).finish()

    assert desk.text == "please write to the whole team."


def test_a_recognizer_that_recovers_reads_what_it_had_missed() -> None:
    desk = Desk(say("please write to the whole team. ... call them. ... and me.", 0.5)).run(3.2)
    desk.broken = True
    desk.run(4.4)
    desk.broken = False
    desk.run(6.5).finish()

    assert desk.text == "please write to the whole team. call them. and me."


def test_speech_the_recognizer_leaves_out_is_read_before_the_end() -> None:
    def forgetful(words: list[Word]) -> list[Word]:
        """What comes after the pause is heard only in a clip that begins with it."""
        return words[:5] if words and words[0].text == "please" else words

    desk = Desk(say("please write to the team, ... and call them today.", 0.5), hears=forgetful).run(4.6).finish()

    assert desk.text == "please write to the team, and call them today."


def test_a_cancelled_dictation_says_nothing_more() -> None:
    desk = Desk(say("please write to the whole team today.", 0.5)).run(2.0)
    desk.dictation.cancel()
    desk.run(5.0)

    assert not desk.of(DictationEnded)


def test_little_silence_is_kept() -> None:
    desk = Desk(say("one ... ... ... two.", 0.5)).run(6.0).finish()

    longest = max(len(audio) for _, audio in desk.read)
    assert longest <= 4 * 0.3 * RATE + 2 * KEPT_SILENCE + RATE
