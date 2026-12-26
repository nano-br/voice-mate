"""One text out of decodes that come back again and again, and that sometimes leave speech out."""

from __future__ import annotations

import pytest

from app.light.audio.clip import RATE
from app.light.hearing.draft import Draft, samples
from app.light.hearing.recognizer import Transcript, Word
from light.stage import say


def draft_of(*voice: tuple[float, float]) -> Draft:
    """Someone spoke between these seconds."""
    draft = Draft(0)
    for start, end in voice:
        draft.spoke(samples(start), samples(end))
    return draft


def read(draft: Draft, end: float, words: list[Word]) -> list[str]:
    """A decode of the open end, up to this second, in which the recognizer heard these words."""
    begin = draft.segment / RATE
    heard = tuple(Word(word.text, word.start - begin, word.end - begin) for word in words)
    return draft.read(draft.segment, samples(end), Transcript(" ".join(word.text for word in words), heard))


SLEEP = say("many people meditate every day ... and sleep better for it.", 0.0)  # a second of silence in the middle
VOICE = ((0.0, 1.5), (2.5, 4.0))


def test_words_heard_before_stay_when_a_decode_leaves_them_out() -> None:
    draft = draft_of(*VOICE)
    read(draft, 2.0, SLEEP[:5])
    read(draft, 4.0, SLEEP[5:])

    assert draft.text == "many people meditate every day and sleep better for it."
    assert not draft.again


def test_a_word_that_moved_a_little_is_not_kept_twice() -> None:
    draft = draft_of((0.0, 1.1), (1.9, 4.5))
    people = say("many people", 0.0)
    read(draft, 2.4, [*people, Word("here", 2.0, 2.3)])
    read(draft, 4.5, [*people, Word("Here,", 2.9, 3.2), Word("too.", 3.6, 3.9)])

    assert draft.text == "many people Here, too."


def test_speech_that_was_never_read_is_read_from_its_own_beginning() -> None:
    draft = draft_of(*VOICE)
    read(draft, 4.0, SLEEP[:5])

    assert draft.again
    assert 1.5 < draft.segment / RATE < 2.5  # the pause before it

    read(draft, 4.0, [Word("And", 2.5, 2.8), *SLEEP[6:]])
    assert not draft.again
    assert draft.text == "many people meditate every day and sleep better for it."


def test_speech_without_a_pause_before_it_is_read_with_the_word_before() -> None:
    draft = draft_of((0.0, 3.0))
    read(draft, 3.0, SLEEP[:4])  # "day" and what follows is missing

    assert draft.again
    assert draft.segment / RATE == pytest.approx(SLEEP[3].start, abs=0.1)
    assert draft.text == "many people meditate every"


def test_a_noise_is_not_read_again_and_again() -> None:
    draft = draft_of(*VOICE)
    read(draft, 4.0, SLEEP[:5])
    read(draft, 4.0, [])
    assert not draft.again

    read(draft, 6.0, [])
    assert not draft.again
    assert draft.text == "many people meditate every day"


def test_a_noise_that_never_ends_stays_cheap_to_read() -> None:
    draft = Draft(0)
    for second in range(2, 120, 2):
        draft.spoke(0, samples(second))
        read(draft, second, [])
        assert samples(second) - draft.segment <= samples(14.0)

    read(draft, 125.0, say("open the budget file please.", 121.0))
    assert draft.text == "open the budget file please."


def test_a_noise_before_the_first_word_changes_nothing() -> None:
    draft = draft_of((0.0, 1.4), (2.5, 4.0))
    read(draft, 4.0, SLEEP[5:])

    assert not draft.again
    assert draft.text == "and sleep better for it."


LONG = say("we took the train to a very old town by the sea and stayed ... until late in the night", 0.0, pace=1.0)
CITY = say("we saw it. then we took the train to a town by the ... sea and stayed until late", 0.0, pace=1.0)


@pytest.mark.parametrize(
    ("heard", "read_again", "expected"),
    [("until", "Until", "until"), ("Paris", "Paris", "Paris"), ("until", "Untill", "untill"), ("Then", "Then", "Then")],
)
def test_a_cut_in_the_middle_of_a_sentence_cannot_be_seen(heard: str, read_again: str, expected: str) -> None:
    before, (first, *after) = LONG[:14], LONG[14:]
    draft = draft_of((0.0, 14.0), (15.0, 20.0))
    read(draft, 18.0, [*before, Word(heard, first.start, first.end), *after[:2]])
    assert 14.0 < draft.segment / RATE < 15.0  # its only breath

    read(draft, 20.0, [Word(read_again, first.start, first.end), *after])
    assert draft.text == f"we took the train to a very old town by the sea and stayed {expected} late in the night"


def test_the_end_of_a_sentence_is_a_better_place_to_cut_than_a_breath() -> None:
    draft = draft_of((0.0, 13.0), (14.0, 19.0))
    told = read(draft, 17.0, CITY[:16])

    assert told == ["we saw it."]
    assert draft.segment / RATE == pytest.approx(CITY[3].start, abs=0.1)


def test_a_sentence_that_was_cut_is_told_whole() -> None:
    draft = draft_of((0.0, 14.0), (15.0, 22.0))
    read(draft, 18.0, LONG[:17])
    rest = say("until late in the night. and then we slept", 15.0, pace=1.0)
    told = [read(draft, 21.0, rest[:6]), read(draft, 22.0, rest[:7])]

    assert told == [[], ["we took the train to a very old town by the sea and stayed until late in the night."]]
