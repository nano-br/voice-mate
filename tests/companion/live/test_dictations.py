"""Every dictation has one end: its text, or why there is none."""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from app.companion.live.contract import DictationLost, DictationNews, DictationView
from app.companion.live.dictations import OPENING_S, WRITING_S, Dictations
from app.protocol.live import (
    Dictate,
    DictationEnded,
    DictationOpened,
    DictationText,
    Fault,
    FaultCode,
    Message,
    Stage,
)


@dataclass
class Desk:
    now: float = 100.0
    sent: list[Message] = field(default_factory=list)
    news: list[DictationNews] = field(default_factory=list)
    changes: int = 0

    def __post_init__(self) -> None:
        self.dictations = Dictations(self.sent.append, lambda: self.now, self.news.append, self._changed)

    def _changed(self) -> None:
        self.changes += 1

    def hears(self, *events: Message) -> Desk:
        for event in events:
            self.dictations.engine_event(event)
        return self

    def passes(self, seconds: float) -> Desk:
        self.now += seconds
        self.dictations.tick()
        return self

    @property
    def view(self) -> DictationView:
        return self.dictations.view


def listening(number: int = 1) -> Desk:
    desk = Desk()
    desk.dictations.begin(number)
    return desk.hears(DictationOpened(number))


def test_from_one_press_to_the_other() -> None:
    desk = Desk()
    desk.dictations.begin(1)
    assert desk.view.phase == "opening"

    desk.hears(DictationOpened(1), DictationText(1, "please write", 6))
    assert desk.view == DictationView("listening", "please write", 6)

    desk.dictations.finish(1)
    desk.dictations.finish(1)
    assert desk.view.phase == "writing"
    assert desk.sent == [Dictate(1, "start"), Dictate(1, "finish")]

    ended = DictationEnded(1, "Please write to them.", 3.0)
    desk.hears(ended)
    assert desk.news == [DictationOpened(1), ended]
    assert desk.view == DictationView()
    assert not desk.dictations.open


def test_a_cancelled_one_is_not_heard_of_again() -> None:
    desk = listening()
    desk.dictations.cancel(1)
    desk.hears(DictationText(1, "please", 0), DictationEnded(1, "please", 1.0))

    assert desk.sent[-1] == Dictate(1, "cancel")
    assert desk.news == [DictationOpened(1)]
    assert not desk.dictations.open


def test_the_last_words_of_one_while_the_next_listens() -> None:
    desk = listening(1).hears(DictationText(1, "the first", 0))
    desk.dictations.finish(1)
    desk.dictations.begin(2)
    assert desk.view.phase == "opening"

    desk.hears(DictationEnded(1, "The first.", 2.0), DictationOpened(2), DictationEnded(2, "The second.", 2.0))
    assert [news.text for news in desk.news if isinstance(news, DictationEnded)] == ["The first.", "The second."]


@pytest.mark.parametrize("code", ["microphone_missing", "microphone_denied", "microphone_failed"])
def test_without_a_microphone_it_ends_at_once(code: FaultCode) -> None:
    desk = Desk()
    desk.dictations.begin(1)
    desk.hears(Fault(code, "in use"))
    assert desk.sent[-1] == Dictate(1, "finish")

    desk.hears(DictationEnded(1, "", 0.0))
    assert desk.news == [DictationLost(1, "microphone", f"{code}: in use")]


def test_a_microphone_that_is_unplugged_does_not_take_the_text_with_it() -> None:
    desk = listening().hears(DictationText(1, "please write", 0), Fault("microphone_missing"))
    desk.hears(DictationEnded(1, "Please write.", 2.0))

    assert desk.news[-1] == DictationLost(1, "microphone", "microphone_missing: ", "Please write.")


def test_a_recognizer_that_fails() -> None:
    desk = listening().hears(Fault("recognition_failed", "bad clip"))
    desk.dictations.finish(1)
    desk.hears(DictationEnded(1, "", 2.0))

    assert desk.news[-1] == DictationLost(1, "engine", "bad clip")


def test_a_voice_that_breaks_has_nothing_to_do_with_a_dictation() -> None:
    ended = DictationEnded(1, "Please write.", 2.0)

    assert listening().hears(Fault("model_broken", "the voice"), ended).news[-1] == ended


def test_nobody_spoke_is_not_a_failure() -> None:
    ended = DictationEnded(1, "", 2.0)
    assert listening().hears(Stage("ready"), Fault("voice_failed"), ended).news[-1] == ended


def test_an_engine_that_dies_leaves_what_was_understood() -> None:
    desk = listening().hears(DictationText(1, "please write", 0), Stage("failed", "it ended by itself"))
    desk.now += 5.0
    desk.dictations.engine_died()
    assert desk.news[-1] == DictationLost(1, "engine", "it ended by itself", "please write")

    desk = listening().hears(Stage("failed", "it ended by itself"))
    desk.dictations.engine_died()
    assert desk.news[-1] == DictationLost(1, "engine", "it ended by itself")
    assert not desk.dictations.open


def test_nothing_waits_for_ever() -> None:
    desk = Desk()
    desk.dictations.begin(1)
    desk.passes(OPENING_S - 1)
    assert desk.dictations.open
    desk.passes(2)
    assert desk.sent[-1] == Dictate(1, "cancel")
    assert isinstance(desk.news[-1], DictationLost) and desk.news[-1].why == "microphone"

    desk = listening().hears(DictationText(1, "please write", 0)).passes(20 * 60)
    assert desk.dictations.open  # a long dictation is not a problem
    desk.dictations.finish(1)
    desk.passes(WRITING_S + 1)
    assert isinstance(desk.news[-1], DictationLost) and desk.news[-1].text == "please write"
