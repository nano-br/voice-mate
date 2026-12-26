"""Which voice speaks, for a language and for what the person chose."""

from __future__ import annotations

from typing import get_args

import pytest

from app.companion.contract import LiveVoice
from app.companion.live.voices import VOICES, voice_of, voices_of
from app.modelstore.catalog import PACKS, VOICE_PACKS


def test_every_voice_that_can_be_chosen_exists() -> None:
    assert {"auto", *VOICES} == set(get_args(LiveVoice))
    assert {voice.pack for voice in VOICES.values()} == VOICE_PACKS
    assert len({(voice.pack, voice.speaker) for voice in VOICES.values()}) == len(VOICES)


@pytest.mark.parametrize("language", ["pt", "en", "es", "ru", "zh"])
def test_a_language_has_the_voices_of_one_pack_and_the_first_is_the_usual(language: str) -> None:
    able = voices_of(language)
    (pack,) = {VOICES[name].pack for name in able}
    assert (pack == "voice-pt") is (language == "pt")
    if language != "zh":  # nobody speaks it yet: what is in English in the answer is still said
        assert language in PACKS[pack].languages
    assert voice_of("auto", language) == able[0]


def test_the_chosen_voice_speaks_when_it_knows_the_language() -> None:
    assert voice_of("beatriz-calm", "pt") == "beatriz-calm"
    assert voice_of("beatriz-calm", "en") == voice_of("auto", "en")
    assert voice_of("7", "en") == "7"
    assert voice_of("7", "pt") == voice_of("auto", "pt")
