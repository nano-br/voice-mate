from __future__ import annotations

import re
import tomllib
import wave
from dataclasses import replace
from pathlib import Path
from typing import get_args

import pytest
from companion_core_fakes import use_english

from app.companion.contract import (
    CUE_NAMES,
    SETTINGS_VERSION,
    CompanionSettings,
    CueSettings,
    DictationLanguage,
    HotkeyBinding,
    UiLanguage,
)
from app.companion.settings_store import (
    SettingsStore,
    dump_settings,
    engine_dir_is_valid,
    normalized,
    parse_settings,
    validate_settings,
)


@pytest.fixture(autouse=True)
def english(monkeypatch: pytest.MonkeyPatch) -> None:
    use_english(monkeypatch)


def _wav(path: Path, *, width: int = 2, seconds: float = 0.1, rate: int = 8000) -> Path:
    with wave.open(str(path), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(width)
        writer.setframerate(rate)
        writer.writeframes(b"\x00" * width * int(rate * seconds))
    return path


def test_round_trip_keeps_every_field(tmp_path: Path) -> None:
    cues = {name: CueSettings() for name in CUE_NAMES}
    cues["ready"] = CueSettings(enabled=False, source="file", preset="soft", file='C:\\Sounds\\a "b".wav', volume=0.25)
    settings = CompanionSettings(
        client_key="abcdef0123456789",
        language="pt-BR",
        dictation_language="ja",
        engine_mode="external",
        wsl_distro="ai-lab",
        engine_dir="/opt/voice mate",
        daemon_port=48000,
        hotkeys=(HotkeyBinding("clipboard", "ctrl+alt+v"), HotkeyBinding("claude_chat", "ctrl+shift+f9")),
        cues_enabled=False,
        master_volume=0.55,
        cues=cues,
        wsl_restart_policy="ask",
        notify_level="errors",
        start_at_login=True,
        tray_icon_visible=False,
        dictation_bar="words",
        stt_mode="gpu",
        stt_cpu_model="medium",
        stt_gpu_model="small",
    )
    text = dump_settings(settings)
    tomllib.loads(text)  # valid TOML
    result = parse_settings(text)
    assert result.problems == ()
    assert not result.read_only
    assert result.settings == settings


def test_layout_matches_the_documented_file() -> None:
    text = dump_settings(CompanionSettings(client_key="k" * 16, engine_mode="wsl2"))
    lines = text.splitlines()
    assert lines[0] == f"version = {SETTINGS_VERSION}"
    assert 'engine_mode = "wsl2"' in lines
    assert "[[hotkeys]]" in lines
    assert "[cues.start]" in lines and "[cues.ai_ready]" in lines
    assert lines.index("[[hotkeys]]") > lines.index("start_at_login = false")
    assert lines.index("tray_icon_visible = true") == lines.index("start_at_login = false") + 1


def test_the_strip_of_the_dictation_defaults_to_the_fox_and_is_parsed_tolerantly() -> None:
    assert CompanionSettings().dictation_bar == "fox"
    assert parse_settings('dictation_bar = "off"').settings.dictation_bar == "off"
    result = parse_settings('dictation_bar = "cat"')
    assert result.settings.dictation_bar == "fox"
    assert any("dictation_bar" in problem for problem in result.problems)


def test_tray_icon_visible_defaults_to_true_and_is_parsed_tolerantly() -> None:
    assert parse_settings("version = 1").settings.tray_icon_visible is True  # absent (older file)
    assert parse_settings("tray_icon_visible = false").settings.tray_icon_visible is False
    result = parse_settings('tray_icon_visible = "no"')
    assert result.settings.tray_icon_visible is True
    assert any("tray_icon_visible" in problem for problem in result.problems)
    for visible in (True, False):
        settings = CompanionSettings(client_key="k" * 16, tray_icon_visible=visible)
        assert parse_settings(dump_settings(settings)).settings.tray_icon_visible is visible


def test_first_run_is_only_flagged_without_a_settings_file(tmp_path: Path) -> None:
    path = tmp_path / "companion.toml"
    assert SettingsStore(path).first_run is True  # and writes the file (client key)
    assert path.is_file()
    assert SettingsStore(path).first_run is False


def test_empty_hotkeys_survive_a_round_trip() -> None:
    settings = CompanionSettings(client_key="k" * 16, hotkeys=())
    assert parse_settings(dump_settings(settings)).settings.hotkeys == ()


def test_invalid_values_fall_back_to_defaults_with_log_lines() -> None:
    text = "\n".join(
        [
            "version = 1",
            'client_key = "bad key with spaces"',
            'language = "klingon"',
            'dictation_language = "klingon"',
            'engine_mode = "docker"',
            'engine_dir = "ai-lab/$(rm -rf ~)"',
            'wsl_distro = "bad name"',
            "daemon_port = 80",
            "master_volume = 3",
            'notify_level = "loud"',
            'stt_mode = "tpu"',
            'stt_gpu_model = "tiny"',
            "start_at_login = 1",
            "mystery = true",
            "[[hotkeys]]",
            'flow = "clipboard"',
            'chord = "shift+a"',
            "[[hotkeys]]",
            'flow = "claude_chat"',
            'chord = "ctrl+alt+a"',
            "[cues.start]",
            'source = "radio"',
            "volume = -1",
            "[cues.nope]",
            "enabled = false",
        ]
    )
    result = parse_settings(text, "win32")
    defaults = CompanionSettings()
    settings = result.settings
    assert settings.client_key == ""
    assert settings.language == defaults.language
    assert settings.dictation_language == "interface"
    assert settings.engine_mode == "wsl2"  # what everybody had when there was no live conversation
    assert settings.engine_dir == ""
    assert settings.wsl_distro == ""
    assert settings.daemon_port == defaults.daemon_port
    assert settings.master_volume == defaults.master_volume
    assert settings.notify_level == defaults.notify_level
    assert settings.start_at_login is False
    assert (settings.stt_mode, settings.stt_gpu_model) == (defaults.stt_mode, defaults.stt_gpu_model)
    assert settings.hotkeys == (HotkeyBinding("claude_chat", "ctrl+alt+a"),)
    assert settings.cues["start"] == CueSettings()
    assert len(result.problems) >= 15
    assert any("mystery" in problem for problem in result.problems)


def test_broken_toml_gives_defaults() -> None:
    result = parse_settings("this is = = not toml", "win32")
    assert result.settings == CompanionSettings(engine_mode="light")
    assert result.problems and result.broken


@pytest.mark.parametrize("content", [b"this is = = not toml", b'language = "\xff\xfe"\n'])
def test_a_broken_file_is_moved_aside_never_overwritten(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "companion.toml"
    path.write_bytes(content)
    store = SettingsStore(path)
    backup = store.broken_backup
    assert backup is not None and backup.parent == tmp_path
    assert re.fullmatch(r"companion\.toml\.broken-\d{8}-\d{6}", backup.name)
    assert backup.read_bytes() == content  # the user's file survives
    assert store.get().client_key  # fresh defaults, written to a new file
    assert parse_settings(path.read_text(encoding="utf-8")).problems == ()


def test_a_second_broken_file_keeps_the_first_backup(tmp_path: Path) -> None:
    path = tmp_path / "companion.toml"
    path.write_bytes(b"first = = broken")
    first = SettingsStore(path).broken_backup
    path.write_bytes(b"second = = broken")  # same second: the name must still be unique
    second = SettingsStore(path).broken_backup
    assert first is not None and second is not None and first != second
    assert first.read_bytes() == b"first = = broken"
    assert second.read_bytes() == b"second = = broken"


def test_a_valid_file_is_not_moved(tmp_path: Path) -> None:
    path = tmp_path / "companion.toml"
    path.write_text('client_key = "abcdefgh12345678"\nlanguage = "klingon"\n', encoding="utf-8")
    store = SettingsStore(path)
    assert store.broken_backup is None
    assert list(tmp_path.glob("companion.toml.broken*")) == []


@pytest.mark.parametrize(
    ("stored", "platform", "expected"),
    [
        ("local", "win32", "light"),
        ("light", "win32", "light"),
        ("light", "linux", "local"),
        ("wsl2", "win32", "wsl2"),
        ("wsl2", "linux", "local"),
        ("external", "win32", "external"),
        ("external", "linux", "external"),
        ("local", "linux", "local"),
    ],
)
def test_engine_mode_must_exist_on_the_platform(stored: str, platform: str, expected: str) -> None:
    result = parse_settings(f'engine_mode = "{stored}"\n', platform)
    assert result.settings.engine_mode == expected
    assert bool(result.problems) == (stored != expected)
    errors = validate_settings(CompanionSettings(engine_mode=stored), platform=platform)  # type: ignore[arg-type]
    assert ("This engine mode is not available on this system." in errors) == (stored != expected)


def test_validation_names_settings_with_localized_labels() -> None:
    cues = {name: CueSettings() for name in CUE_NAMES}
    cues["start"] = CueSettings(source="radio")  # type: ignore[arg-type]
    errors = validate_settings(CompanionSettings(cues=cues, language="tlh"))  # type: ignore[arg-type]
    assert "Invalid value for Recording started." in errors
    assert "Invalid value for Language." in errors
    errors = validate_settings(CompanionSettings(dictation_language="tlh"))  # type: ignore[arg-type]
    assert errors == ["Invalid value for Dictation language."]


def test_newer_version_is_read_only(tmp_path: Path) -> None:
    path = tmp_path / "companion.toml"
    path.write_text('version = 99\nclient_key = "abcdefgh12345678"\nlanguage = "es"\n', encoding="utf-8")
    store = SettingsStore(path)
    assert store.read_only
    assert store.get().language == "es"
    with pytest.raises(PermissionError):
        store.save(store.get())
    assert "version = 99" in path.read_text(encoding="utf-8")


def test_store_generates_and_persists_a_client_key(tmp_path: Path) -> None:
    path = tmp_path / "sub" / "companion.toml"
    store = SettingsStore(path)
    key = store.get().client_key
    assert len(key) == 32
    assert path.is_file()
    assert SettingsStore(path).get().client_key == key


def test_save_keeps_the_client_key_and_writes_lf(tmp_path: Path) -> None:
    path = tmp_path / "companion.toml"
    store = SettingsStore(path)
    key = store.get().client_key
    store.save(replace(store.get(), client_key="", language="es"))
    assert store.get().client_key == key
    raw = path.read_bytes()
    assert b"\r\n" not in raw
    assert SettingsStore(path).get().language == "es"


@pytest.mark.parametrize("language", get_args(UiLanguage))
def test_every_ui_language_round_trips(tmp_path: Path, language: UiLanguage) -> None:
    path = tmp_path / "companion.toml"
    store = SettingsStore(path)
    store.save(replace(store.get(), language=language))
    assert f'language = "{language}"' in path.read_text(encoding="utf-8")
    assert SettingsStore(path).get().language == language
    assert validate_settings(replace(store.get(), language=language)) == []


@pytest.mark.parametrize("bad", ['a"b', "a$b", "a`b", "a\nb", "a\rb", "a\\b", "ai-lab\\"])
def test_engine_dir_rejects_shell_breaking_characters(bad: str) -> None:
    assert not engine_dir_is_valid(bad)
    errors = validate_settings(CompanionSettings(engine_dir=bad))
    assert any("engine folder" in error for error in errors)


def test_engine_dir_accepts_spaces_and_quotes_inside_the_double_quotes() -> None:
    assert engine_dir_is_valid("my projects/voice-mate")
    assert engine_dir_is_valid("it's/here")
    assert validate_settings(CompanionSettings(engine_dir="my projects/voice-mate")) == []


def test_validate_reports_hotkey_problems() -> None:
    settings = CompanionSettings(
        hotkeys=(
            HotkeyBinding("clipboard", "ctrl+alt+v"),
            HotkeyBinding("claude_chat", "Alt+Ctrl+V"),
            HotkeyBinding("other", "f12"),
            HotkeyBinding("clipboard", "ctrl+alt+b"),
        )
    )
    errors = validate_settings(settings)
    assert "Ctrl+Alt+V is assigned to more than one action." in errors
    assert "f12 is not a valid hotkey." in errors
    assert "The action clipboard has more than one hotkey." in errors


def test_validate_ranges_and_literals() -> None:
    errors = validate_settings(
        CompanionSettings(daemon_port=22, master_volume=1.5, wsl_distro="no spaces allowed", notify_level="x")  # type: ignore[arg-type]
    )
    assert "The port must be between 1024 and 65535." in errors
    assert "The volume must be between 0 and 1." in errors
    assert "The WSL distribution name is not valid." in errors
    assert "Invalid value for Notifications." in errors


def test_validate_custom_cue_files(tmp_path: Path) -> None:
    good = _wav(tmp_path / "good.wav")
    eight = _wav(tmp_path / "eight.wav", width=1)
    long = _wav(tmp_path / "long.wav", seconds=11, rate=1000)
    wide = _wav(tmp_path / "wide.wav", width=3)
    junk = tmp_path / "junk.wav"
    junk.write_bytes(b"not a wav at all")

    def errors_for(path: Path) -> list[str]:
        cues = {name: CueSettings() for name in CUE_NAMES}
        cues["error"] = CueSettings(source="file", file=str(path))
        return validate_settings(CompanionSettings(cues=cues))

    assert errors_for(good) == []
    assert errors_for(eight) == []
    assert errors_for(long) == ["The sound file for the Error cue is longer than 10 seconds."]
    assert errors_for(wide) == ["The sound file for the Error cue must be a PCM 8 or 16-bit WAV file."]
    assert errors_for(junk) == ["The sound file for the Error cue must be a PCM 8 or 16-bit WAV file."]
    assert errors_for(tmp_path / "missing.wav") == ["The sound file for the Error cue was not found."]


def test_normalized_cleans_chords_and_home_prefix() -> None:
    settings = normalized(
        CompanionSettings(engine_dir="~/ai-lab/voice-mate", hotkeys=(HotkeyBinding("clipboard", "Alt+Ctrl+V"),))
    )
    assert settings.engine_dir == "ai-lab/voice-mate"
    assert settings.hotkeys == (HotkeyBinding("clipboard", "ctrl+alt+v"),)


def test_dictation_language_defaults_to_the_interface_and_falls_back_with_a_log_line() -> None:
    assert CompanionSettings().dictation_language == "interface"
    assert parse_settings("version = 1").settings.dictation_language == "interface"  # an older file
    result = parse_settings('dictation_language = "klingon"')
    assert result.settings.dictation_language == "interface"
    assert any("dictation_language" in problem for problem in result.problems)
    result = parse_settings("dictation_language = 3")
    assert result.settings.dictation_language == "interface"
    assert any("dictation_language" in problem for problem in result.problems)


@pytest.mark.parametrize("dictation", get_args(DictationLanguage))
def test_every_dictation_language_round_trips(tmp_path: Path, dictation: DictationLanguage) -> None:
    path = tmp_path / "companion.toml"
    store = SettingsStore(path)
    store.save(replace(store.get(), dictation_language=dictation))
    assert f'dictation_language = "{dictation}"' in path.read_text(encoding="utf-8")
    assert SettingsStore(path).get().dictation_language == dictation
    assert validate_settings(replace(store.get(), dictation_language=dictation)) == []


def test_the_dictation_language_options_are_a_subset_of_the_engines() -> None:
    from app.core.config import TranscriptionLanguage

    assert set(get_args(DictationLanguage)) - {"interface"} <= set(get_args(TranscriptionLanguage))


def test_the_assistant_shortcuts_only_conflict_while_the_assistant_is_on() -> None:
    from app.companion.contract import AssistantSettings

    old_file = (HotkeyBinding("clipboard", "ctrl+alt+s"),)  # the assistant's default "talk" keys
    assert validate_settings(CompanionSettings(hotkeys=old_file)) == []
    on = CompanionSettings(hotkeys=old_file, assistant=AssistantSettings(mode="own_session"))
    assert "Ctrl+Alt+S is assigned to more than one action." in validate_settings(on)


def test_a_new_install_on_windows_dictates_with_the_light_engine() -> None:
    assert parse_settings("", "win32").settings.engine_mode == "light"
    assert parse_settings("", "linux").settings.engine_mode == "local"
    assert parse_settings('engine_mode = "wsl2"\n', "win32").settings.engine_mode == "wsl2"


# --- who already used VoiceMate -----------------------------------------------------------------------------

EARLIER = 'version = 1\nclient_key = "test-client-key-0001"\nengine_mode = "wsl2"\nengine_dir = "ai-lab/voice-mate"\n'


def test_who_already_used_it_gets_nothing_new_without_asking(tmp_path: Path) -> None:
    path = tmp_path / "companion.toml"
    path.write_text(EARLIER, encoding="utf-8")
    store = SettingsStore(path, platform="win32")

    settings = store.get()
    assert store.upgraded and not store.first_run
    assert (settings.engine_mode, settings.dictation_bar, settings.live.talk_hotkey) == ("wsl2", "off", "")
    assert not settings.live.welcomed

    again = SettingsStore(path, platform="win32")  # it was written down: what is new is offered once
    assert again.get() == settings and not again.upgraded


def test_a_new_installation_gets_everything(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "companion.toml", platform="win32")
    settings = store.get()
    assert store.first_run and not store.upgraded
    assert (settings.engine_mode, settings.dictation_bar, settings.live.talk_hotkey) == ("light", "fox", "ctrl+alt+m")


def test_a_file_of_a_newer_version_is_not_an_earlier_one(tmp_path: Path) -> None:
    path = tmp_path / "companion.toml"
    path.write_text(EARLIER.replace("version = 1", "version = 99"), encoding="utf-8")
    store = SettingsStore(path, platform="win32")
    assert store.read_only and not store.upgraded
    assert "version = 99" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("text", "mode"),
    [
        ("", "light"),
        ("version = 1\n[live]\n", "light"),
        ('version = 1\nengine_mode = "wls2"\n[live]\n', "light"),
        ('version = 1\nengine_mode = "wls2"\n', "wsl2"),
        ('version = 1\nengine_mode = "wls2"\nengine_dir = "ai-lab/voice-mate"\n[live]\n', "wsl2"),
        ('version = 1\nwsl_distro = "ai-lab"\n[live]\n', "wsl2"),
        ("= = [", "light"),  # nothing in it can be read
        ('engine_mode = "wsl2"\n= = [', "wsl2"),
        ('engine_mode = "wls2"\n= = [', "wsl2"),
        ('engine_mode = "external"\n[live]\n= = [', "external"),
        ('engine_mode = "light"\n[live]\n= = [', "light"),
        ('engine_mode = "local"\n[live]\n= = [', "light"),  # not on Windows
    ],
)
def test_a_file_with_a_mistake_does_not_change_the_engine_of_anybody(text: str, mode: str) -> None:
    assert parse_settings(text, "win32").settings.engine_mode == mode


def test_a_file_that_is_not_text_keeps_the_engine_too(tmp_path: Path) -> None:
    path = tmp_path / "companion.toml"
    path.write_bytes(b'engine_mode = "wsl2"\nlanguage = "\xff\xfe"\n')
    store = SettingsStore(path, platform="win32")
    assert store.get().engine_mode == "wsl2"
    assert store.broken_backup is not None


def test_outside_windows_no_shortcut_is_held_for_a_conversation_that_is_not_there(tmp_path: Path) -> None:
    fresh = SettingsStore(tmp_path / "companion.toml", platform="linux").get()
    for settings in (fresh, parse_settings("", "linux").settings, parse_settings("version = 1", "linux").settings):
        assert settings.live.talk_hotkey == ""
        flow = replace(settings, hotkeys=(HotkeyBinding("clipboard", "ctrl+alt+m"),))
        assert validate_settings(flow, platform="linux") == []
