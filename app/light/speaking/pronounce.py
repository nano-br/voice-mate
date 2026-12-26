"""How some words are written for the voice, so that it says them right.

In a Portuguese sentence the voice reads "GitHub" like somebody who never heard of it. The captions
keep the word as it is; only the voice gets the other spelling. Each spelling was chosen by what the
recognizer understood of it, in the middle of four sentences; a word that was understood as it is
has no place here.
"""

from __future__ import annotations

import functools
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Final

from app.protocol.live import SpokenName

_WORDS: Final[dict[str, dict[str, str]]] = {
    "pt": {
        "api": "a pê i",
        "array": "arrêi",
        "aws": "a dáblio ésse",
        "backend": "beck end",
        "branch": "brâncht",
        "branches": "brântches",
        "bug": "bâg",
        "cache": "késh",
        "caches": "késhis",
        "ci": "cê i",
        "claude": "Clód",
        "claude code": "Clódi Côudi",
        "cli": "cê éle i",
        "code review": "côudi riviú",
        "commits": "comits",
        "feature": "fítchor",
        "features": "fítchers",
        "git": "Guiti",
        "github": "Guit Râb",
        "id": "i dê",
        "json": "djêisson",
        "lint": "línti",
        "localhost": "lôcal rôust",
        "log": "lóg",
        "login": "lóguin",
        "merge": "mârdji",
        "openai": "Ôupen êi ái",
        "prompt": "prômpiti",
        "prompts": "prômpts",
        "pull request": "pul ricuést",
        "pull requests": "púl riquéstis",
        "query": "cuéri",
        "readme": "ridmí",
        "server": "sârver",
        "staging": "stêidjing",
        "string": "istríng",
        "strings": "strings",  # only the singular goes wrong
        "url": "u erre éle",
        "voicemate": "Vóice Meit",
    },
}
# Only when it is the name of somebody: "mate", in Portuguese, is a tea.
_NAMES: Final[dict[str, dict[str, str]]] = {
    "pt": {"Mate": "Meit"},
}
# How the letters are called, for what is said letter by letter.
_LETTERS: Final[dict[str, dict[str, str]]] = {
    "pt": dict(
        zip(
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
            "a bê cê dê ê éfe gê agá i jota cá éle eme ene ó pê quê erre ésse tê u vê dáblio xis ípsilon zê".split(),
            strict=True,
        )
    ),
}
# HTML, CPF: nobody can say them in any other way. The ones that have a vowel may be words, like
# NASA, so those are known one by one.
_ONLY_CONSONANTS: Final = "[B-DF-HJ-NP-TV-XZ]{2,5}"
# The century XV, the chapter XXI. Up to ten, they may be read in two ways: "chapter two", "John the second".
_ROMAN: Final = "(?=[XVI]{2})X{1,3}(?:IX|IV|V?I{0,3})"


def names_said(names: Iterable[SpokenName], known: Mapping[str, str]) -> dict[str, str]:
    """How the names sound, of the ones that are not said as they are written."""
    said = {name.written: name.said or known.get(name.written, "") for name in names}
    return {written: sound for written, sound in said.items() if written and sound}


def one_of(words: Iterable[str]) -> str:
    """A pattern for any of them, the longest first. With none, one that never matches."""
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True)) or "(?!)"


def roman(number: str) -> int:
    values = [{"X": 10, "V": 5, "I": 1}[letter] for letter in number]
    return sum(-one if one < after else one for one, after in zip(values, [*values[1:], 0], strict=True))


def for_the_voice(text: str, language: str, names: tuple[SpokenName, ...] = ()) -> str:
    """The text as the voice has to read it."""
    spellings = _spellings(language, names)
    if spellings.pattern is None:
        return text
    return spellings.pattern.sub(spellings.of, text)


@dataclass(frozen=True)
class _Spellings:
    pattern: re.Pattern[str] | None
    names: dict[str, str]
    words: dict[str, str]
    letters: dict[str, str]

    def of(self, found: re.Match[str]) -> str:
        name, number, word, initials, plural = found.groups()
        if name:
            return self.names[name]
        if number:
            return str(roman(number))
        # A letter such as the Turkish dotless i matches the table, and is not in it.
        said = self.words.get(word.lower(), word) if word else " ".join(self.letters[letter] for letter in initials)
        return said + (plural or "")


@functools.lru_cache(maxsize=4)
def _spellings(language: str, names: tuple[SpokenName, ...]) -> _Spellings:
    said = names_said(names, _NAMES.get(language, {}))
    words = _WORDS.get(language, {})
    letters = _LETTERS.get(language, {})
    if not said and not words and not letters:
        return _Spellings(None, said, words, letters)
    numbers, initials = (_ROMAN, _ONLY_CONSONANTS) if letters else ("(?!)", "(?!)")
    pattern = re.compile(rf"(?<!\w)(?:({one_of(said)})|({numbers})|(?:((?i:{one_of(words)}))|({initials}))(s)?)(?!\w)")
    return _Spellings(pattern, said, words, letters)
