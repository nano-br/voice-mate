"""What can be chosen in the settings of the live conversation, in words."""

from __future__ import annotations

from typing import get_args

import pytest

pytest.importorskip("PySide6")

from app.companion.contract import (  # noqa: E402
    AssistantPermission,
    LiveLanguage,
    LiveLook,
    LiveSpeech,
)
from app.companion.live.voices import voices_of  # noqa: E402
from app.companion.ui.live import choices  # noqa: E402
from app.modelstore.catalog import PACKS, PackId  # noqa: E402
from app.protocol.live import Patience  # noqa: E402


@pytest.mark.parametrize(
    ("listed", "values"),
    [
        (choices.languages(), get_args(LiveLanguage)),
        # full screen is a button of the window, it is never a saved choice
        (choices.looks(), tuple(look for look in get_args(LiveLook) if look != "full")),
        (choices.patiences(), get_args(Patience)),
        (choices.permissions(), get_args(AssistantPermission)),
    ],
    ids=["languages", "looks", "patiences", "permissions"],
)
def test_every_value_is_offered_once_with_a_name(listed: list[choices.Option], values: tuple[str, ...]) -> None:
    assert sorted(str(option["value"]) for option in listed) == sorted(values)
    assert all(option["name"] for option in listed)


def test_every_recognizer_is_offered_to_some_language() -> None:
    offered = {str(option["value"]) for language in ("pt", "en", "zh") for option in choices.recognizers(language)}
    assert offered == set(get_args(LiveSpeech))
    assert all(option["name"] for option in choices.recognizers("pt"))


@pytest.mark.parametrize("language", ["pt", "en", "zh"])
def test_only_the_recognizers_that_understand_the_language_are_offered(language: str) -> None:
    offered = choices.recognizers(language)
    assert offered[0]["value"] == "auto"
    able = {pack for pack in get_args(LiveSpeech) if pack != "auto" and language in PACKS[pack].languages}
    assert {option["value"] for option in offered[1:]} == able
    for option in offered[1:]:
        noncommercial = PACKS[option["value"]].noncommercial  # type: ignore[index]
        assert ("Not for commercial use." in option["note"]) is noncommercial


@pytest.mark.parametrize("language", ["pt", "en"])
def test_the_voices_of_a_language_go_from_one_end_to_the_other(language: str) -> None:
    voices = choices.voices(language)
    depths = [voice["depth"] for voice in voices]
    assert {voice["value"] for voice in voices} == set(voices_of(language))
    assert depths == sorted(depths)
    assert (depths[0], depths[-1]) == (0.0, 1.0)


def test_a_voice_has_a_number_and_the_list_goes_from_high_to_deep() -> None:
    listed = choices.voices("pt")
    names = {str(voice["value"]): voice["name"] for voice in listed}
    assert (names["1"], names["10"]) == ("Voice 1", "Voice 10")
    assert (listed[0]["depth"], listed[-1]["depth"]) == (0.0, 1.0)
    assert choices.voice_ends("pt") == ["Higher", "Deeper"]


@pytest.mark.parametrize(
    ("count", "words"),
    [(0, "1 MB"), (90_400_000, "90 MB"), (999_000_000, "999 MB"), (1_000_000_000, "1.0 GB"), (2_460_000_000, "2.5 GB")],
)
def test_a_size_is_told_in_its_unit(count: int, words: str) -> None:
    assert choices.size(count) == words


@pytest.mark.parametrize(
    ("done", "speed", "words"),
    [
        (50_000_000, 0.0, "50 of 200 MB"),
        (0, 1_000_000.0, "0 of 200 MB"),
        (150_000_000, 1_000_000.0, "150 of 200 MB  ·  less than a minute"),
        (140_000_000, 1_000_000.0, "140 of 200 MB  ·  about 1 min"),
        (79_000_000, 1_000_000.0, "79 of 200 MB  ·  about 3 min"),
    ],
)
def test_the_progress_tells_how_long_it_still_takes_once_known(done: int, speed: float, words: str) -> None:
    assert choices.progress(done, 200_000_000, speed) == words


@pytest.mark.parametrize("pack", list(PACKS))
def test_every_pack_has_a_name_and_a_purpose(pack: PackId) -> None:
    name, purpose = choices.pack_words(pack)
    assert name and purpose
