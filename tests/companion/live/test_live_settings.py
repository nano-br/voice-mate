"""The settings of the live conversation: kept, repaired and explained."""

from __future__ import annotations

import gettext
from dataclasses import replace

import pytest

from app import i18n
from app.companion.contract import CompanionSettings, HotkeyBinding, LiveSettings, all_hotkeys, live_hotkeys
from app.companion.live.voices import voice_of
from app.companion.settings_store import dump_settings, normalized, parse_settings, validate_settings


@pytest.fixture(autouse=True)
def english(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(i18n, "_translation", gettext.NullTranslations())


def test_everything_is_kept() -> None:
    live = LiveSettings(
        welcomed=True,
        name='Pi "poca"',
        name_said="Pí",
        person_said="Djoana",
        language="es",
        look="floating",
        talk_hotkey="ctrl+shift+f8",
        wait_for_phrase=True,
        wake_sensitivity=0.7,
        speech="stt-eu-light",
        voice="3",
        voice_speed=1.2,
        voice_size=1.1,
        volume=0.6,
        input_device="Mic (USB)",
        output_device="Speakers",
        patience="patient",
        interruptions=False,
        remove_echo=False,
        model="sonnet",
        task_model="opus",
    )
    result = parse_settings(dump_settings(CompanionSettings(client_key="k" * 16, live=live)))

    assert result.problems == ()
    assert result.settings.live == live


def test_what_is_wrong_goes_back_to_the_default_and_is_told() -> None:
    result = parse_settings(
        """
        [live]
        look = "hologram"
        voice = "zoe"
        voice_speed = "fast"
        wait_for_phrase = "yes"
        talk_hotkey = "ctrl+"
        name = "a\\u0007b"
        person_said = "a\\u0007b"
        welcomed = "yes"
        future = 1
        """
    )

    assert result.settings.live == LiveSettings()
    told = " | ".join(result.problems)
    wrong = ("look", "voice", "voice_speed", "wait_for_phrase", "talk_hotkey", "live.name", "live.person_said")
    for name in (*wrong, "welcomed", "future"):
        assert name in told


@pytest.mark.parametrize(
    "gone",
    [
        "beatriz",
        "beatriz-calm",
        "beatriz-lively",
        "beatriz-tender",
        "beatriz-soft",
        "beatriz-little",
        "beatriz-breathy",
    ],
)
def test_who_had_chosen_a_voice_that_is_gone_gets_the_usual_one(gone: str) -> None:
    result = parse_settings(f'[live]\nvoice = "{gone}"')

    assert result.settings.live.voice == "auto"
    assert voice_of(result.settings.live.voice, "pt") == "1"
    assert "voice" in result.problems[0]


def test_a_section_that_is_not_a_table() -> None:
    result = parse_settings("live = 3")
    assert result.settings.live == LiveSettings()
    assert "live: expected a table" in result.problems[0]


def test_an_older_file_keeps_its_own_hotkeys() -> None:
    default = LiveSettings().talk_hotkey
    older = f'[[hotkeys]]\nflow = "clipboard"\nchord = "{default}"\n'
    settings = parse_settings(older).settings

    assert settings.hotkeys == (HotkeyBinding("clipboard", default),)
    assert settings.live.talk_hotkey == ""
    assert live_hotkeys(settings) == ()
    assert validate_settings(settings) == []


def test_its_hotkey_counts_with_the_others() -> None:
    settings = CompanionSettings(client_key="k" * 16)
    assert [binding.flow for binding in live_hotkeys(settings)] == ["live_talk"]
    assert live_hotkeys(settings)[0] in all_hotkeys(settings)

    same = replace(settings, hotkeys=(HotkeyBinding("clipboard", settings.live.talk_hotkey),))
    assert any("more than one action" in error for error in validate_settings(same))


def test_values_the_window_cannot_save() -> None:
    settings = CompanionSettings(client_key="k" * 16, live=LiveSettings(voice_speed=9.0, talk_hotkey="ctrl+"))
    errors = validate_settings(settings)

    assert len(errors) == 2


def test_names_and_chords_are_tidied() -> None:
    settings = CompanionSettings(live=LiveSettings(name="  Pi   poca ", talk_hotkey="Alt+Ctrl+J"))
    live = normalized(settings).live

    assert (live.name, live.talk_hotkey) == ("Pi poca", "ctrl+alt+j")
