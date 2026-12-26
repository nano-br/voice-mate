"""The first words of an answer, whose sound is ready."""

from __future__ import annotations

import pytest

from app.companion.live.openers import opener_of, openers
from app.companion.live.reply import speakable

LANGUAGES = ("pt", "en", "es", "ru", "zh")


@pytest.mark.parametrize("language", LANGUAGES)
def test_an_opener_is_short_and_a_voice_says_it_as_it_is_written(language: str) -> None:
    texts = [opener.text for opener in openers(language)]

    assert len(texts) >= 15
    assert len(set(texts)) == len(texts)
    for text in texts:
        assert speakable(text) == text
        assert text[-1] in ",.!，。！" and text[:-1].strip("¡")
        assert len(text) <= 18  # a second of voice: the answer comes behind it


def test_a_language_is_found_by_its_first_letters() -> None:
    assert openers("pt_BR") == openers("pt")
    assert openers("fr") == ()


@pytest.mark.parametrize(
    ("text", "length"),
    [
        ("Olha, eu iria.", 5),
        (" \nOlha, eu iria.", 7),
        ("Olha", 0),
        ("Olha que lindo", 0),
        ("Eu iria. Olha, eu iria.", 0),
        ("", 0),
    ],
)
def test_an_opener_is_found_only_at_the_beginning(text: str, length: int) -> None:
    assert opener_of(text, ("Olha,", "Sim,")) == length


def test_the_longest_opener_wins() -> None:
    assert opener_of("好的！我来做。", ("好", "好的！")) == 3
