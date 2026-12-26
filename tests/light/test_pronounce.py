"""What the voice reads instead of a word it would say wrong."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from app.light.speaking import pronounce
from app.light.speaking.pronounce import for_the_voice
from app.protocol.live import SpokenName

MATE = SpokenName("Mate")
REAL = pronounce._WORDS


@pytest.fixture(autouse=True)
def few_words(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(pronounce, "_WORDS", {"pt": {"github": "Guitirrâb", "pull request": "Pul Riquést"}})
    pronounce._spellings.cache_clear()
    yield
    pronounce._spellings.cache_clear()


@pytest.mark.parametrize(
    ("text", "read"),
    [
        ("Está no GitHub.", "Está no Guitirrâb."),
        ("github, GITHUB!", "Guitirrâb, Guitirrâb!"),
        ("Abri dois pull requests.", "Abri dois Pul Riquésts."),
        ("O githubber e o meu_github ficam.", "O githubber e o meu_github ficam."),
        ("Nada disso aqui.", "Nada disso aqui."),
        ("", ""),
    ],
)
def test_whole_words_are_read_as_they_sound(text: str, read: str) -> None:
    assert for_the_voice(text, "pt") == read


@pytest.mark.parametrize(
    ("text", "read"),
    [
        ("O século XV e o XXI.", "O século 15 e o 21."),
        ("Capítulos XIV, XIX e XXXIX.", "Capítulos 14, 19 e 39."),
        ("Capítulo IV de João Paulo II.", "Capítulo IV de João Paulo II."),  # "quarto", "segundo"
        ("Uma camisa XL, em CD.", "Uma camisa xis éle, em cê dê."),
    ],
)
def test_a_roman_number_is_not_read_letter_by_letter(text: str, read: str) -> None:
    assert for_the_voice(text, "pt") == read


def test_a_letter_that_only_looks_like_one_of_ours_does_no_harm() -> None:
    assert for_the_voice("Está no g\u0131thub.", "pt") == "Está no g\u0131thub."


def test_a_language_that_reads_them_right_keeps_them() -> None:
    assert for_the_voice("It is on GitHub.", "en") == "It is on GitHub."


@pytest.mark.parametrize(
    ("text", "read"),
    [
        ("Abre o HTML e os PDFs.", "Abre o agá tê eme éle e os pê dê éfes."),
        ("O CPF, por favor?", "O cê pê éfe, por favor?"),
        ("A NASA e o SUS ficam.", "A NASA e o SUS ficam."),
        ("Hmm, bebi H2O e vi o MP3.", "Hmm, bebi H2O e vi o MP3."),
    ],
)
def test_what_has_no_vowel_is_said_letter_by_letter(text: str, read: str) -> None:
    assert for_the_voice(text, "pt") == read


def test_a_name_is_only_a_name_when_it_is_written_as_one() -> None:
    assert for_the_voice("Eu sou o Mate, e tomo mate.", "pt", (MATE,)) == "Eu sou o Meit, e tomo mate."
    assert for_the_voice("Tomo Mate.", "pt") == "Tomo Mate."  # nobody here has this name


def test_the_person_knows_better_how_a_name_sounds() -> None:
    names = (SpokenName("Mate", "Meiti"), SpokenName("Joana", "Djoana"))
    assert for_the_voice("Oi, Joana! Aqui é o Mate.", "pt", names) == "Oi, Djoana! Aqui é o Meiti."
    assert for_the_voice("Hi, Joana!", "en", names) == "Hi, Djoana!"


@pytest.mark.parametrize("name", [SpokenName(""), SpokenName("", "nobody"), SpokenName("Luna"), SpokenName("(.*", "?")])
def test_any_name_is_safe(name: SpokenName) -> None:
    assert for_the_voice("Oi! Tudo bem?", "pt", (name,)) == "Oi! Tudo bem?"


@pytest.mark.parametrize("language", list(REAL))
def test_every_word_of_the_table_is_found_as_people_write_it(language: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pronounce, "_WORDS", REAL)
    pronounce._spellings.cache_clear()
    for word, sound in REAL[language].items():
        assert word == word.lower() and sound.strip()
        for written in (word, word.upper(), word.capitalize()):
            assert for_the_voice(f"O {written}, sim.", language) == f"O {sound}, sim."
    assert for_the_voice("Os bugs dos pull requests e das branches.", "pt") == (
        "Os bâgs dos púl riquéstis e das brântches."
    )
    pronounce._spellings.cache_clear()
