"""companion.toml: read with tomllib, written by a small writer of our own.

Layout and rules: docs/companion-app.md, "Settings file". Invalid or unknown values
fall back to their defaults with a log line (never an exception); a file written by a
newer version is loaded read-only. `validate` is the check applied before saving, and
returns localized messages for the settings window.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import sys
import threading
import time
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Final, TypeVar, get_args

from app.companion.chords import display_chord, normalize_chord
from app.companion.contract import (
    ASSISTANT_HOTKEY_ACTIONS,
    CUE_NAMES,
    DEFAULT_TTS_URL,
    SETTINGS_VERSION,
    AnswerDelivery,
    AssistantEffort,
    AssistantMode,
    AssistantModel,
    AssistantPermission,
    AssistantSettings,
    AssistantVoiceSource,
    CompanionSettings,
    CueName,
    CuePreset,
    CueSettings,
    CueSource,
    DictationBarLook,
    DictationLanguage,
    EngineMode,
    ExpressionsMode,
    HotkeyBinding,
    LiveLanguage,
    LiveLook,
    LiveSettings,
    LiveSpeech,
    LiveVoice,
    NotifyLevel,
    PersonalitySource,
    SkillLanguage,
    TtsChoice,
    UiLanguage,
    WslRestartPolicy,
    all_hotkeys,
    assistant_hotkeys,
)
from app.companion.cues import MAX_CUSTOM_SECONDS, check_cue_file, cue_label
from app.i18n import _
from app.protocol.live import Patience
from app.protocol.models import SttMode, SttModel
from app.protocol.tts_provider import url_is_valid, value_is_safe

log = logging.getLogger(__name__)

# The spawn command is `bash -lc 'cd "$HOME/<engine_dir>" && ...'`: these would break out
# of the double quotes or run code (docs/companion-app.md, "Supervisor (WSL2)"); a
# backslash would escape the closing quote.
ENGINE_DIR_FORBIDDEN: Final = frozenset('"$`\\\n\r')
_DISTRO_RE: Final = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_FLOW_RE: Final = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]{0,63}$")
_CLIENT_KEY_RE: Final = re.compile(r"^[A-Za-z0-9_-]{8,128}$")
_ENGINE_LINE: Final = re.compile(r'^\s*engine_mode\s*=\s*"(\w+)"', re.MULTILINE)
PORT_MIN: Final = 1024
PORT_MAX: Final = 65535
BROKEN_SUFFIX: Final = ".broken"
SKILL_FILE_NAME: Final = "SKILL.md"
# `[assistant]` keys of older versions: `enabled = true` (and `mode = "on"`) meant own_session.
_LEGACY_ASSISTANT_KEYS: Final = frozenset({"enabled"})
# What the numbers of the `[live]` table may be.
LIVE_RANGES: Final[Mapping[str, tuple[float, float]]] = {
    "wake_sensitivity": (0.0, 1.0),
    "voice_speed": (0.7, 1.5),
    "voice_size": (0.8, 1.4),
    "volume": (0.0, 1.0),
}
_LIVE_CHOICES: Final[Mapping[str, tuple[str, ...]]] = {
    "language": get_args(LiveLanguage),
    "look": get_args(LiveLook),
    "speech": get_args(LiveSpeech),
    "voice": get_args(LiveVoice),
    "patience": get_args(Patience),
    "model": get_args(AssistantModel),
    "task_model": get_args(AssistantModel),
}
_ASSISTANT_HOTKEY_FIELDS: Final = ("talk_hotkey", "window_hotkey", "mode_hotkey", "back_hotkey", "digest_hotkey")

_T = TypeVar("_T")


def new_client_key() -> str:
    return secrets.token_hex(16)


def engine_dir_is_valid(value: str) -> bool:
    return not any(char in ENGINE_DIR_FORBIDDEN for char in value)


def tts_url_is_valid(value: str) -> bool:
    """A provider address that is safe on the engine command line (it travels as a flag)."""
    return url_is_valid(value) and value_is_safe(value)


def tts_voice_is_valid(value: str) -> bool:
    return value_is_safe(value)


def tts_token_is_valid(value: str) -> bool:
    return value.isprintable()


def tts_start_command_is_valid(value: str) -> bool:
    """One line: it travels in an environment variable and runs through the shell as typed."""
    return value.isprintable()


def wsl_distro_is_valid(value: str) -> bool:
    return value == "" or _DISTRO_RE.match(value) is not None


def platform_engine_mode(platform: str) -> EngineMode:
    """The default engine mode of a platform (`sys.platform` value)."""
    return "light" if platform == "win32" else "local"


def new_settings(platform: str) -> CompanionSettings:
    """What a new installation starts with."""
    settings = CompanionSettings(engine_mode=platform_engine_mode(platform))
    if platform != "win32":  # there is no live conversation to call, and no window to free the shortcut
        settings = replace(settings, live=replace(settings.live, talk_hotkey=""))
    return settings


def _earlier_settings(platform: str) -> CompanionSettings:
    """What a file from before the live conversation leaves open: as it was, until they ask for it."""
    engine: EngineMode = "wsl2" if platform == "win32" else "local"
    return CompanionSettings(engine_mode=engine, dictation_bar="off", live=LiveSettings(talk_hotkey=""))


def _settings_after(broken: str, platform: str) -> CompanionSettings:
    """The defaults, once a file cannot be read, with the engine it names: maybe the only one they have."""
    earlier = "engine_mode" in broken and "[live]" not in broken
    defaults = _earlier_settings(platform) if earlier else new_settings(platform)
    named = _ENGINE_LINE.search(broken)
    for mode in get_args(EngineMode):
        if named is not None and named[1] == mode and engine_mode_supported(mode, platform):
            return replace(defaults, engine_mode=mode)
    return defaults


def engine_mode_supported(mode: str, platform: str) -> bool:
    """light and wsl2 need Windows, local needs a non-Windows host; external works everywhere."""
    if mode == "external":
        return True
    return mode in ("light", "wsl2") if platform == "win32" else mode == "local"


def field_label(field_name: str) -> str:
    """Localized name of a setting, for validation messages."""
    cue = next((name for name in CUE_NAMES if field_name == f"cues.{name}"), None)
    if cue is not None:
        return cue_label(cue)
    labels = {
        "language": _("Language"),
        "dictation_language": _("Dictation language"),
        "dictation_bar": _("While I dictate"),
        "engine_mode": _("Engine mode"),
        "wsl_restart_policy": _("WSL restart"),
        "notify_level": _("Notifications"),
        "hotkeys": _("Hotkeys"),
        "stt_mode": _("Transcription"),
        "stt_cpu_model": _("CPU model"),
        "stt_gpu_model": _("GPU model"),
        "assistant.mode": _("Assistant mode"),
        "assistant.model": _("Assistant model"),
        "assistant.effort": _("Assistant effort"),
        "assistant.expressions": _("Expression tags"),
        "assistant.permission_mode": _("Permissions"),
        "assistant.skill_language": _("Skill language"),
        "assistant.answer_delivery": _("Answers from other conversations"),
        "assistant.new_conversation_model": _("Model of new conversations"),
        "assistant.new_conversation_effort": _("Effort of new conversations"),
        "assistant.personality_source": _("Personality"),
        "assistant.speak_replies": _("Speak the replies"),
        "assistant.voice_source": _("Voice source"),
        "assistant.voice": _("Assistant voice"),
        "live.name": _("Name of the companion"),
        "live.name_said": _("How the companion's name sounds"),
        "live.person_said": _("How your name sounds"),
        "live.language": _("Language of the conversation"),
        "live.look": _("How the conversation appears"),
        "live.wake_sensitivity": _("How easily the phrase wakes it"),
        "live.speech": _("Speech recognition of the conversation"),
        "live.voice": _("Voice of the companion"),
        "live.voice_speed": _("Speed of the voice"),
        "live.voice_size": _("Size of the voice"),
        "live.volume": _("Volume of the conversation"),
        "live.input_device": _("Microphone"),
        "live.output_device": _("Loudspeaker"),
        "live.patience": _("How long it waits for you"),
        "live.model": _("Model that talks"),
        "live.task_model": _("Model that does the tasks"),
        "tts_engine": _("Voice engine"),
        "tts_url": _("Provider address"),
        "tts_voice": _("Voice"),
        "tts_token": _("Token"),
        "tts_start_command": _("Start command"),
    }
    return labels.get(field_name, field_name)


# --- reading -------------------------------------------------------------------------


@dataclass(frozen=True)
class LoadResult:
    settings: CompanionSettings
    read_only: bool  # written by a newer version: never overwrite it
    problems: tuple[str, ...]  # English log lines (values that fell back to defaults)
    missing: bool = False  # no file yet
    broken: bool = False  # not readable as TOML at all: defaults, the file is kept aside
    earlier: bool = False  # written before there was a live conversation


class _Reader:
    def __init__(self, data: Mapping[str, object]) -> None:
        self.data = data
        self.problems: list[str] = []

    def problem(self, text: str) -> None:
        self.problems.append(text)

    def literal(self, key: str, options: tuple[_T, ...], default: _T, table: Mapping[str, object] | None = None) -> _T:
        source = self.data if table is None else table
        if key not in source:
            return default
        value = source[key]
        for option in options:
            if value == option:
                return option
        self.problem(f"{key}: invalid value {value!r}, using {default!r}")
        return default

    def boolean(self, key: str, default: bool, table: Mapping[str, object] | None = None) -> bool:
        source = self.data if table is None else table
        if key not in source:
            return default
        value = source[key]
        if isinstance(value, bool):
            return value
        self.problem(f"{key}: expected true/false, got {value!r}")
        return default

    def text(self, key: str, default: str, table: Mapping[str, object] | None = None) -> str:
        source = self.data if table is None else table
        if key not in source:
            return default
        value = source[key]
        if isinstance(value, str):
            return value
        self.problem(f"{key}: expected a string, got {value!r}")
        return default

    def number(
        self, key: str, default: float, low: float, high: float, table: Mapping[str, object] | None = None
    ) -> float:
        source = self.data if table is None else table
        if key not in source:
            return default
        value = source[key]
        if isinstance(value, int | float) and not isinstance(value, bool) and low <= value <= high:
            return float(value)
        self.problem(f"{key}: expected a number from {low:g} to {high:g}, got {value!r}")
        return default

    def unit_float(self, key: str, default: float, table: Mapping[str, object] | None = None) -> float:
        return self.number(key, default, 0.0, 1.0, table)


def _read_hotkeys(reader: _Reader, default: tuple[HotkeyBinding, ...]) -> tuple[HotkeyBinding, ...]:
    if "hotkeys" not in reader.data:
        return default
    raw = reader.data["hotkeys"]
    if not isinstance(raw, list):
        reader.problem(f"hotkeys: expected an array of tables, got {raw!r}")
        return default
    bindings: list[HotkeyBinding] = []
    seen_flows: set[str] = set()
    seen_chords: set[str] = set()
    for entry in raw:
        if not isinstance(entry, dict):
            reader.problem(f"hotkeys: ignoring {entry!r}")
            continue
        flow = entry.get("flow")
        chord = normalize_chord(entry["chord"]) if isinstance(entry.get("chord"), str) else None
        if not isinstance(flow, str) or _FLOW_RE.match(flow) is None or chord is None:
            reader.problem(f"hotkeys: ignoring invalid entry {entry!r}")
            continue
        if flow in seen_flows or chord in seen_chords:
            reader.problem(f"hotkeys: ignoring duplicate entry {entry!r}")
            continue
        seen_flows.add(flow)
        seen_chords.add(chord)
        bindings.append(HotkeyBinding(flow, chord))
    return tuple(bindings)


def _read_cues(reader: _Reader) -> dict[CueName, CueSettings]:
    cues: dict[CueName, CueSettings] = {name: CueSettings() for name in CUE_NAMES}
    raw = reader.data.get("cues", {})
    if not isinstance(raw, dict):
        reader.problem(f"cues: expected tables, got {raw!r}")
        return cues
    base = CueSettings()
    for name, table in raw.items():
        cue = next((cue for cue in CUE_NAMES if cue == name), None)
        if cue is None or not isinstance(table, dict):
            reader.problem(f"cues: ignoring unknown cue {name!r}")
            continue
        cues[cue] = CueSettings(
            enabled=reader.boolean("enabled", base.enabled, table),
            source=reader.literal("source", get_args(CueSource), base.source, table),
            preset=reader.literal("preset", get_args(CuePreset), base.preset, table),
            file=reader.text("file", base.file, table),
            volume=reader.unit_float("volume", base.volume, table),
        )
    return cues


def personality_file_is_valid(value: str) -> bool:
    """Empty (none), or an existing Markdown file."""
    if not value:
        return True
    path = Path(value)
    return path.suffix.lower() == ".md" and path.is_file()


def custom_skill_dir_is_valid(value: str) -> bool:
    """Empty (the packaged skill), or a folder that holds a SKILL.md."""
    return not value or (Path(value) / SKILL_FILE_NAME).is_file()


def _assistant_mode(reader: _Reader, raw: dict[str, object], default: AssistantMode) -> AssistantMode:
    """`mode`, accepting the on/off switch of older versions."""
    if raw.get("mode") == "on":
        return "own_session"
    enabled = raw.get("enabled")
    if "mode" not in raw and isinstance(enabled, bool):
        return "own_session" if enabled else "off"
    return reader.literal("mode", get_args(AssistantMode), default, raw)


def _personality_source(
    reader: _Reader, raw: dict[str, object], personality_file: str, default: PersonalitySource
) -> PersonalitySource:
    """`personality_source`; older versions had only the file: a file set means "file"."""
    if "personality_source" not in raw:
        return "file" if personality_file else default
    return reader.literal("personality_source", get_args(PersonalitySource), default, raw)


def _chord(reader: _Reader, raw: dict[str, object], table: str, key: str, default: str) -> str:
    chord = reader.text(key, default, raw)
    if not chord:
        return ""
    normal = normalize_chord(chord)
    if normal is None:
        reader.problem(f"{table}.{key}: invalid hotkey {chord!r}, using {default!r}")
        return default
    return normal


def _assistant_voice(reader: _Reader, raw: dict[str, object], default: str) -> str:
    voice = reader.text("voice", default, raw)
    if not tts_token_is_valid(voice):
        reader.problem("assistant.voice: forbidden characters, using the default voice")
        return default
    return voice


def _read_assistant(reader: _Reader) -> AssistantSettings:
    defaults = AssistantSettings()
    raw = reader.data.get("assistant", {})
    if not isinstance(raw, dict):
        reader.problem(f"assistant: expected a table, got {raw!r}")
        return defaults
    for key in raw:
        if key not in {item.name for item in fields(AssistantSettings)} and key not in _LEGACY_ASSISTANT_KEYS:
            reader.problem(f"assistant: ignoring unknown setting {key!r}")
    personality_file = reader.text("personality_file", defaults.personality_file, raw)
    # Only the extension is checked here: a file that is unavailable right now (moved vault,
    # unplugged disk) must not be dropped, validate_settings checks that it exists.
    if personality_file and Path(personality_file).suffix.lower() != ".md":
        reader.problem(f"assistant.personality_file: {personality_file!r} is not a .md file")
        personality_file = defaults.personality_file
    custom_skill_dir = reader.text("custom_skill_dir", defaults.custom_skill_dir, raw)
    return AssistantSettings(
        mode=_assistant_mode(reader, raw, defaults.mode),
        model=reader.literal("model", get_args(AssistantModel), defaults.model, raw),
        effort=reader.literal("effort", get_args(AssistantEffort), defaults.effort, raw),
        voice_commands=reader.boolean("voice_commands", defaults.voice_commands, raw),
        expressions=reader.literal("expressions", get_args(ExpressionsMode), defaults.expressions, raw),
        user_name=reader.text("user_name", defaults.user_name, raw),
        personality_source=_personality_source(reader, raw, personality_file, defaults.personality_source),
        personality_file=personality_file,
        obsidian_vault=reader.text("obsidian_vault", defaults.obsidian_vault, raw),
        desktop_conversation=reader.text("desktop_conversation", defaults.desktop_conversation, raw),
        permission_mode=reader.literal("permission_mode", get_args(AssistantPermission), defaults.permission_mode, raw),
        resume_permission_mode=reader.text("resume_permission_mode", defaults.resume_permission_mode, raw).strip(),
        skill_language=reader.literal("skill_language", get_args(SkillLanguage), defaults.skill_language, raw),
        custom_skill_dir=custom_skill_dir,
        talk_hotkey=_chord(reader, raw, "assistant", "talk_hotkey", defaults.talk_hotkey),
        window_hotkey=_chord(reader, raw, "assistant", "window_hotkey", defaults.window_hotkey),
        mode_hotkey=_chord(reader, raw, "assistant", "mode_hotkey", defaults.mode_hotkey),
        back_hotkey=_chord(reader, raw, "assistant", "back_hotkey", defaults.back_hotkey),
        digest_hotkey=_chord(reader, raw, "assistant", "digest_hotkey", defaults.digest_hotkey),
        answer_delivery=reader.literal("answer_delivery", get_args(AnswerDelivery), defaults.answer_delivery, raw),
        speak_replies=reader.boolean("speak_replies", defaults.speak_replies, raw),
        voice_source=reader.literal("voice_source", get_args(AssistantVoiceSource), defaults.voice_source, raw),
        voice=_assistant_voice(reader, raw, defaults.voice),
        new_conversation_model=reader.literal(
            "new_conversation_model", get_args(AssistantModel), defaults.new_conversation_model, raw
        ),
        new_conversation_effort=reader.literal(
            "new_conversation_effort", get_args(AssistantEffort), defaults.new_conversation_effort, raw
        ),
        desktop_profile_auto_update=reader.boolean(
            "desktop_profile_auto_update", defaults.desktop_profile_auto_update, raw
        ),
        desktop_profile_override=reader.text("desktop_profile_override", defaults.desktop_profile_override, raw),
    )


def _read_live(reader: _Reader, defaults: LiveSettings, taken: tuple[HotkeyBinding, ...]) -> LiveSettings:
    """`taken` are the other hotkeys: one of them may be the default of the live conversation."""
    raw = reader.data.get("live", {})
    if not isinstance(raw, dict):
        reader.problem(f"live: expected a table, got {raw!r}")
        raw = {}
    for key in raw:
        if key not in {item.name for item in fields(LiveSettings)}:
            reader.problem(f"live: ignoring unknown setting {key!r}")
    if "talk_hotkey" not in raw and defaults.talk_hotkey in {binding.chord for binding in taken}:
        defaults = replace(defaults, talk_hotkey="")

    def number(key: str, default: float) -> float:
        return reader.number(key, default, *LIVE_RANGES[key], raw)

    return LiveSettings(
        name=_live_text(reader, raw, "name", defaults.name),
        name_said=_live_text(reader, raw, "name_said", defaults.name_said),
        person_said=_live_text(reader, raw, "person_said", defaults.person_said),
        language=reader.literal("language", get_args(LiveLanguage), defaults.language, raw),
        look=reader.literal("look", get_args(LiveLook), defaults.look, raw),
        talk_hotkey=_chord(reader, raw, "live", "talk_hotkey", defaults.talk_hotkey),
        wait_for_phrase=reader.boolean("wait_for_phrase", defaults.wait_for_phrase, raw),
        wake_sensitivity=number("wake_sensitivity", defaults.wake_sensitivity),
        speech=reader.literal("speech", get_args(LiveSpeech), defaults.speech, raw),
        voice=reader.literal("voice", get_args(LiveVoice), defaults.voice, raw),
        voice_speed=number("voice_speed", defaults.voice_speed),
        voice_size=number("voice_size", defaults.voice_size),
        volume=number("volume", defaults.volume),
        input_device=_live_text(reader, raw, "input_device", defaults.input_device),
        output_device=_live_text(reader, raw, "output_device", defaults.output_device),
        patience=reader.literal("patience", get_args(Patience), defaults.patience, raw),
        interruptions=reader.boolean("interruptions", defaults.interruptions, raw),
        remove_echo=reader.boolean("remove_echo", defaults.remove_echo, raw),
        model=reader.literal("model", get_args(AssistantModel), defaults.model, raw),
        task_model=reader.literal("task_model", get_args(AssistantModel), defaults.task_model, raw),
        welcomed=reader.boolean("welcomed", defaults.welcomed, raw),
        claude_code=reader.boolean("claude_code", defaults.claude_code, raw),
        memory=reader.boolean("memory", defaults.memory, raw),
    )


def _live_text(reader: _Reader, raw: dict[str, object], key: str, default: str) -> str:
    text = reader.text(key, default, raw)
    if text.isprintable():
        return text
    reader.problem(f"live.{key}: control characters, using {default!r}")
    return default


def parse_settings(text: str, platform: str = sys.platform) -> LoadResult:
    """Parse companion.toml text. Never raises: broken values fall back to defaults."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        problem = f"companion.toml is not valid TOML ({exc}); using defaults"
        return LoadResult(_settings_after(text, platform), False, (problem,), broken=True)
    earlier = "version" in data and "live" not in data
    defaults = _earlier_settings(platform) if earlier else new_settings(platform)
    reader = _Reader(data)
    version = data.get("version", SETTINGS_VERSION)
    read_only = False
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        reader.problem(f"version: invalid value {version!r}, assuming {SETTINGS_VERSION}")
        version = SETTINGS_VERSION
    elif version > SETTINGS_VERSION:
        read_only = True
        reader.problem(f"version {version} is newer than {SETTINGS_VERSION}: settings are read-only")

    client_key = reader.text("client_key", "")
    if client_key and _CLIENT_KEY_RE.match(client_key) is None:
        reader.problem("client_key: invalid, a new one will be generated")
        client_key = ""
    engine_dir = reader.text("engine_dir", defaults.engine_dir)
    if not engine_dir_is_valid(engine_dir):
        reader.problem(f"engine_dir: forbidden characters in {engine_dir!r}")
        engine_dir = defaults.engine_dir
    wsl_distro = reader.text("wsl_distro", defaults.wsl_distro)
    if not wsl_distro_is_valid(wsl_distro):
        reader.problem(f"wsl_distro: invalid name {wsl_distro!r}")
        wsl_distro = defaults.wsl_distro
    tts_url = reader.text("tts_url", defaults.tts_url)
    if not tts_url_is_valid(tts_url):
        reader.problem(f"tts_url: invalid address {tts_url!r}")
        tts_url = defaults.tts_url
    tts_voice = reader.text("tts_voice", defaults.tts_voice)
    if not tts_voice_is_valid(tts_voice):
        reader.problem(f"tts_voice: forbidden characters in {tts_voice!r}")
        tts_voice = defaults.tts_voice
    tts_token = reader.text("tts_token", defaults.tts_token)
    if not tts_token_is_valid(tts_token):
        reader.problem("tts_token: forbidden characters, ignoring it")
        tts_token = defaults.tts_token
    tts_start_command = reader.text("tts_start_command", defaults.tts_start_command)
    if not tts_start_command_is_valid(tts_start_command):
        reader.problem("tts_start_command: line breaks or control characters, ignoring it")
        tts_start_command = defaults.tts_start_command
    port = data.get("daemon_port", defaults.daemon_port)
    if not isinstance(port, int) or isinstance(port, bool) or not PORT_MIN <= port <= PORT_MAX:
        reader.problem(f"daemon_port: invalid value {port!r}")
        port = defaults.daemon_port
    # Where the mode cannot be read, whoever has the WSL engine keeps it.
    fallback: EngineMode = "wsl2" if platform == "win32" and (engine_dir or wsl_distro) else defaults.engine_mode
    engine_mode = reader.literal("engine_mode", get_args(EngineMode), fallback)
    if not engine_mode_supported(engine_mode, platform):
        reader.problem(f"engine_mode: {engine_mode!r} is not available on {platform}, using {fallback!r}")
        engine_mode = fallback

    settings = CompanionSettings(
        version=version,
        client_key=client_key,
        language=reader.literal("language", get_args(UiLanguage), defaults.language),
        dictation_language=reader.literal(
            "dictation_language", get_args(DictationLanguage), defaults.dictation_language
        ),
        dictation_bar=reader.literal("dictation_bar", get_args(DictationBarLook), defaults.dictation_bar),
        engine_mode=engine_mode,
        wsl_distro=wsl_distro,
        engine_dir=engine_dir,
        daemon_port=port,
        hotkeys=_read_hotkeys(reader, defaults.hotkeys),
        cues_enabled=reader.boolean("cues_enabled", defaults.cues_enabled),
        master_volume=reader.unit_float("master_volume", defaults.master_volume),
        cues=_read_cues(reader),
        wsl_restart_policy=reader.literal(
            "wsl_restart_policy", get_args(WslRestartPolicy), defaults.wsl_restart_policy
        ),
        notify_level=reader.literal("notify_level", get_args(NotifyLevel), defaults.notify_level),
        start_at_login=reader.boolean("start_at_login", defaults.start_at_login),
        tray_icon_visible=reader.boolean("tray_icon_visible", defaults.tray_icon_visible),
        stt_mode=reader.literal("stt_mode", get_args(SttMode), defaults.stt_mode),
        stt_cpu_model=reader.literal("stt_cpu_model", get_args(SttModel), defaults.stt_cpu_model),
        stt_gpu_model=reader.literal("stt_gpu_model", get_args(SttModel), defaults.stt_gpu_model),
        assistant=_read_assistant(reader),
        tts_engine=reader.literal("tts_engine", get_args(TtsChoice), defaults.tts_engine),
        tts_url=tts_url,
        tts_voice=tts_voice,
        tts_token=tts_token,
        tts_start_command=tts_start_command,
    )
    taken = settings.hotkeys + assistant_hotkeys(settings)
    settings = replace(settings, live=_read_live(reader, defaults.live, taken))
    known = {field.name for field in fields(CompanionSettings)}
    for key in data:
        if key not in known:
            reader.problem(f"ignoring unknown setting {key!r}")
    return LoadResult(settings, read_only, tuple(reader.problems), earlier=earlier)


# --- writing -------------------------------------------------------------------------


def _toml_string(value: str) -> str:
    out = ['"']
    for char in value:
        if char == "\\":
            out.append("\\\\")
        elif char == '"':
            out.append('\\"')
        elif char == "\n":
            out.append("\\n")
        elif char == "\t":
            out.append("\\t")
        elif char == "\r":
            out.append("\\r")
        elif ord(char) < 0x20 or ord(char) == 0x7F:
            out.append(f"\\u{ord(char):04X}")
        else:
            out.append(char)
    out.append('"')
    return "".join(out)


def _toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(float(value))
    if isinstance(value, str):
        return _toml_string(value)
    raise TypeError(f"unsupported TOML value: {value!r}")


def dump_settings(settings: CompanionSettings) -> str:
    """The documented layout (top-level keys, [[hotkeys]], then one [cues.<name>] per cue)."""
    lines = [
        f"version = {_toml_value(settings.version)}",
        f"client_key = {_toml_value(settings.client_key)}",
        f"language = {_toml_value(settings.language)}",
        f"dictation_language = {_toml_value(settings.dictation_language)}",
        f"dictation_bar = {_toml_value(settings.dictation_bar)}",
        f"engine_mode = {_toml_value(settings.engine_mode)}",
        f"wsl_distro = {_toml_value(settings.wsl_distro)}",
        f"engine_dir = {_toml_value(settings.engine_dir)}",
        f"daemon_port = {_toml_value(settings.daemon_port)}",
        f"cues_enabled = {_toml_value(settings.cues_enabled)}",
        f"master_volume = {_toml_value(float(settings.master_volume))}",
        f"wsl_restart_policy = {_toml_value(settings.wsl_restart_policy)}",
        f"notify_level = {_toml_value(settings.notify_level)}",
        f"start_at_login = {_toml_value(settings.start_at_login)}",
        f"tray_icon_visible = {_toml_value(settings.tray_icon_visible)}",
        f"stt_mode = {_toml_value(settings.stt_mode)}",
        f"stt_cpu_model = {_toml_value(settings.stt_cpu_model)}",
        f"stt_gpu_model = {_toml_value(settings.stt_gpu_model)}",
        f"tts_engine = {_toml_value(settings.tts_engine)}",
        f"tts_url = {_toml_value(settings.tts_url)}",
        f"tts_voice = {_toml_value(settings.tts_voice)}",
        f"tts_token = {_toml_value(settings.tts_token)}",
        f"tts_start_command = {_toml_value(settings.tts_start_command)}",
    ]
    if not settings.hotkeys:
        lines.append("hotkeys = []")  # explicit: no hotkeys at all (absent = defaults)
    for binding in settings.hotkeys:
        lines += ["", "[[hotkeys]]", f"flow = {_toml_value(binding.flow)}", f"chord = {_toml_value(binding.chord)}"]
    for cue in CUE_NAMES:
        cue_settings = settings.cues.get(cue, CueSettings())
        lines += [
            "",
            f"[cues.{cue}]",
            f"enabled = {_toml_value(cue_settings.enabled)}",
            f"source = {_toml_value(cue_settings.source)}",
            f"preset = {_toml_value(cue_settings.preset)}",
            f"file = {_toml_value(cue_settings.file)}",
            f"volume = {_toml_value(float(cue_settings.volume))}",
        ]
    assistant = settings.assistant
    lines += [
        "",
        "[assistant]",
        f"mode = {_toml_value(assistant.mode)}",
        f"model = {_toml_value(assistant.model)}",
        f"effort = {_toml_value(assistant.effort)}",
        f"voice_commands = {_toml_value(assistant.voice_commands)}",
        f"expressions = {_toml_value(assistant.expressions)}",
        f"user_name = {_toml_value(assistant.user_name)}",
        f"personality_source = {_toml_value(assistant.personality_source)}",
        f"personality_file = {_toml_value(assistant.personality_file)}",
        f"obsidian_vault = {_toml_value(assistant.obsidian_vault)}",
        f"desktop_conversation = {_toml_value(assistant.desktop_conversation)}",
        f"permission_mode = {_toml_value(assistant.permission_mode)}",
        f"resume_permission_mode = {_toml_value(assistant.resume_permission_mode)}",
        f"skill_language = {_toml_value(assistant.skill_language)}",
        f"custom_skill_dir = {_toml_value(assistant.custom_skill_dir)}",
        f"answer_delivery = {_toml_value(assistant.answer_delivery)}",
        f"speak_replies = {_toml_value(assistant.speak_replies)}",
        f"voice_source = {_toml_value(assistant.voice_source)}",
        f"voice = {_toml_value(assistant.voice)}",
        f"new_conversation_model = {_toml_value(assistant.new_conversation_model)}",
        f"new_conversation_effort = {_toml_value(assistant.new_conversation_effort)}",
        f"desktop_profile_auto_update = {_toml_value(assistant.desktop_profile_auto_update)}",
        f"desktop_profile_override = {_toml_value(assistant.desktop_profile_override)}",
    ]
    lines += [f"{key} = {_toml_value(getattr(assistant, key))}" for key in _ASSISTANT_HOTKEY_FIELDS]
    lines += ["", "[live]"]
    lines += [f"{item.name} = {_toml_value(getattr(settings.live, item.name))}" for item in fields(LiveSettings)]
    return "\n".join(lines) + "\n"


# --- validation ------------------------------------------------------------------------


def validate_settings(
    settings: CompanionSettings, *, check_files: bool = True, platform: str = sys.platform
) -> list[str]:
    """Localized problems that block saving; empty = valid."""
    errors: list[str] = []

    def literal_ok(value: object, options: tuple[object, ...]) -> bool:
        return value in options

    for field_name, value, options in (
        ("language", settings.language, get_args(UiLanguage)),
        ("dictation_language", settings.dictation_language, get_args(DictationLanguage)),
        ("dictation_bar", settings.dictation_bar, get_args(DictationBarLook)),
        ("engine_mode", settings.engine_mode, get_args(EngineMode)),
        ("wsl_restart_policy", settings.wsl_restart_policy, get_args(WslRestartPolicy)),
        ("notify_level", settings.notify_level, get_args(NotifyLevel)),
        ("stt_mode", settings.stt_mode, get_args(SttMode)),
        ("stt_cpu_model", settings.stt_cpu_model, get_args(SttModel)),
        ("stt_gpu_model", settings.stt_gpu_model, get_args(SttModel)),
        ("tts_engine", settings.tts_engine, get_args(TtsChoice)),
    ):
        if not literal_ok(value, options):
            errors.append(_("Invalid value for {setting}.").format(setting=field_label(field_name)))
    if literal_ok(settings.engine_mode, get_args(EngineMode)) and not engine_mode_supported(
        settings.engine_mode, platform
    ):
        errors.append(_("This engine mode is not available on this system."))
    if not engine_dir_is_valid(settings.engine_dir):
        errors.append(_("The engine folder cannot contain quotes, $, backticks, backslashes or line breaks."))
    if not wsl_distro_is_valid(settings.wsl_distro):
        errors.append(_("The WSL distribution name is not valid."))
    if not tts_url_is_valid(settings.tts_url):
        errors.append(_("The provider address must look like http://127.0.0.1:8765 (no spaces, quotes or $)."))
    if not tts_voice_is_valid(settings.tts_voice):
        errors.append(_("The voice id cannot contain spaces, quotes, $, backticks, backslashes or line breaks."))
    if not tts_token_is_valid(settings.tts_token):
        errors.append(_("The token cannot contain line breaks or other control characters."))
    if not tts_start_command_is_valid(settings.tts_start_command):
        errors.append(_("The start command must be a single line."))
    if not tts_token_is_valid(settings.assistant.voice):
        errors.append(_("The assistant voice cannot contain line breaks or other control characters."))
    if not PORT_MIN <= settings.daemon_port <= PORT_MAX:
        errors.append(_("The port must be between {low} and {high}.").format(low=PORT_MIN, high=PORT_MAX))
    if not 0.0 <= settings.master_volume <= 1.0:
        errors.append(_("The volume must be between 0 and 1."))

    seen_flows: set[str] = set()
    seen_chords: set[str] = set()
    for binding in all_hotkeys(settings):
        chord = normalize_chord(binding.chord)
        if chord is None:
            errors.append(_("{hotkey} is not a valid hotkey.").format(hotkey=binding.chord))
            continue
        if _FLOW_RE.match(binding.flow) is None:
            errors.append(_("Invalid value for {setting}.").format(setting=field_label("hotkeys")))
            continue
        if binding.flow in seen_flows:
            errors.append(_("The action {flow} has more than one hotkey.").format(flow=binding.flow))
        if chord in seen_chords:
            errors.append(_("{hotkey} is assigned to more than one action.").format(hotkey=display_chord(chord)))
        seen_flows.add(binding.flow)
        seen_chords.add(chord)

    for cue in CUE_NAMES:
        cue_settings = settings.cues.get(cue, CueSettings())
        if not 0.0 <= cue_settings.volume <= 1.0:
            errors.append(_("The volume must be between 0 and 1."))
        if not literal_ok(cue_settings.source, get_args(CueSource)) or not literal_ok(
            cue_settings.preset, get_args(CuePreset)
        ):
            errors.append(_("Invalid value for {setting}.").format(setting=field_label(f"cues.{cue}")))
            continue
        if cue_settings.source != "file" or not check_files:
            continue
        problem = check_cue_file(cue_settings.file)
        label = cue_label(cue)
        if problem == "missing":
            errors.append(_("The sound file for the {cue} cue was not found.").format(cue=label))
        elif problem == "format":
            errors.append(_("The sound file for the {cue} cue must be a PCM 8 or 16-bit WAV file.").format(cue=label))
        elif problem == "too_long":
            errors.append(
                _("The sound file for the {cue} cue is longer than {seconds} seconds.").format(
                    cue=label, seconds=int(MAX_CUSTOM_SECONDS)
                )
            )
    assistant = settings.assistant
    for name, choice, allowed in (
        ("assistant.mode", assistant.mode, get_args(AssistantMode)),
        ("assistant.model", assistant.model, get_args(AssistantModel)),
        ("assistant.effort", assistant.effort, get_args(AssistantEffort)),
        ("assistant.expressions", assistant.expressions, get_args(ExpressionsMode)),
        ("assistant.permission_mode", assistant.permission_mode, get_args(AssistantPermission)),
        ("assistant.skill_language", assistant.skill_language, get_args(SkillLanguage)),
        ("assistant.answer_delivery", assistant.answer_delivery, get_args(AnswerDelivery)),
        ("assistant.new_conversation_model", assistant.new_conversation_model, get_args(AssistantModel)),
        ("assistant.new_conversation_effort", assistant.new_conversation_effort, get_args(AssistantEffort)),
        ("assistant.personality_source", assistant.personality_source, get_args(PersonalitySource)),
    ):
        if not literal_ok(choice, allowed):
            errors.append(_("Invalid value for {setting}.").format(setting=field_label(name)))
    if assistant.personality_source == "file" and not assistant.personality_file:
        errors.append(_("Choose the personality file, or another personality option."))
    elif (
        check_files
        and assistant.personality_source == "file"
        and not personality_file_is_valid(assistant.personality_file)
    ):
        errors.append(_("The personality file must be an existing Markdown (.md) file."))
    if check_files and not custom_skill_dir_is_valid(assistant.custom_skill_dir):
        errors.append(_("The custom skill folder must contain a SKILL.md file."))
    live = settings.live
    wrong = [key for key, options in _LIVE_CHOICES.items() if getattr(live, key) not in options]
    wrong += [key for key, (low, high) in LIVE_RANGES.items() if not low <= getattr(live, key) <= high]
    texts = ("name", "name_said", "person_said", "input_device", "output_device")
    wrong += [key for key in texts if not getattr(live, key).isprintable()]
    errors += [_("Invalid value for {setting}.").format(setting=field_label(f"live.{key}")) for key in wrong]
    # One message per distinct problem (the volume check may repeat per cue).
    return list(dict.fromkeys(errors))


def normalized(settings: CompanionSettings) -> CompanionSettings:
    """Canonical chords ("Ctrl+Alt+V" -> "ctrl+alt+v") and engine_dir without a leading "~/"."""
    hotkeys = tuple(HotkeyBinding(b.flow, normalize_chord(b.chord) or b.chord) for b in settings.hotkeys)
    engine_dir = settings.engine_dir.strip()
    if engine_dir == "~":
        engine_dir = ""
    elif engine_dir.startswith("~/"):
        engine_dir = engine_dir[2:]
    return replace(
        settings,
        hotkeys=hotkeys,
        engine_dir=engine_dir,
        wsl_distro=settings.wsl_distro.strip(),
        assistant=replace(
            settings.assistant.with_hotkeys(
                {
                    action: normalize_chord(settings.assistant.hotkey(action)) or settings.assistant.hotkey(action)
                    for action in ASSISTANT_HOTKEY_ACTIONS
                }
            ),
            user_name=settings.assistant.user_name.strip(),
            personality_file=settings.assistant.personality_file.strip(),
            desktop_conversation=settings.assistant.desktop_conversation.strip(),
            custom_skill_dir=settings.assistant.custom_skill_dir.strip(),
            obsidian_vault=settings.assistant.obsidian_vault.strip(),
            desktop_profile_override=settings.assistant.desktop_profile_override.strip(),
            voice=settings.assistant.voice.strip(),
        ),
        live=replace(
            settings.live,
            name=" ".join(settings.live.name.split()),
            talk_hotkey=normalize_chord(settings.live.talk_hotkey) or settings.live.talk_hotkey,
        ),
        tts_url=settings.tts_url.strip() or DEFAULT_TTS_URL,
        tts_voice=settings.tts_voice.strip(),
        tts_token=settings.tts_token.strip(),
        tts_start_command=settings.tts_start_command.strip(),
    )


# --- the store -----------------------------------------------------------------------------


class SettingsStore:
    """Loads once, hands out immutable settings, writes atomically (temp file + replace).

    A file that is not readable as TOML is moved aside to `<name>.broken-<timestamp>` (never
    overwritten) before the defaults are written: `broken_backup` says where it went."""

    def __init__(self, path: Path, *, platform: str = sys.platform) -> None:
        self._path = path
        self.platform = platform
        self._lock = threading.Lock()
        self.broken_backup: Path | None = None
        result = self._load()
        # No settings file existed yet: this is the first run (first-run tips).
        self.first_run = result.missing
        # Now it is rewritten, so this is only true once (what is new is offered, never turned on).
        self.upgraded = result.earlier and not result.read_only
        self._settings = result.settings
        self._read_only = result.read_only

    @property
    def path(self) -> Path:
        return self._path

    @property
    def read_only(self) -> bool:
        return self._read_only

    def get(self) -> CompanionSettings:
        """Cached in memory (no I/O): the latest normalized settings, including values the
        core fills in itself (client_key, a detected engine_dir, the OS autostart state)."""
        return self._settings

    def _load(self) -> LoadResult:
        defaults = new_settings(self.platform)
        writable = True
        try:
            text = self._path.read_bytes().decode("utf-8")
        except FileNotFoundError:
            result = LoadResult(defaults, False, (), missing=True)
        except UnicodeDecodeError as exc:
            legible = exc.object.decode("utf-8", errors="replace")
            problem = f"not UTF-8 text ({exc}); using defaults"
            result = LoadResult(_settings_after(legible, self.platform), False, (problem,), broken=True)
        except OSError as exc:
            # Cannot even read it (permissions?): use the defaults, but never write over it.
            result = LoadResult(defaults, False, (f"unreadable ({exc}); using defaults",))
            writable = False
        else:
            result = parse_settings(text, self.platform)
        for problem in result.problems:
            log.warning("settings: %s", problem)
        if result.broken:
            writable = self._move_aside()
        settings = normalized(result.settings)
        unwritten = result.earlier
        if not settings.client_key:
            settings = replace(settings, client_key=new_client_key())
            unwritten = True
        if unwritten and not result.read_only and writable:
            try:
                self._write(settings)
            except OSError as exc:
                log.warning("settings: cannot write %s (%s)", self._path, exc)
        return replace(result, settings=settings)

    def _move_aside(self) -> bool:
        # Timestamped, so a second broken file never replaces the first backup.
        stamp = time.strftime("%Y%m%d-%H%M%S")
        backup = self._path.with_name(f"{self._path.name}{BROKEN_SUFFIX}-{stamp}")
        counter = 1
        while backup.exists():
            backup = self._path.with_name(f"{self._path.name}{BROKEN_SUFFIX}-{stamp}-{counter}")
            counter += 1
        try:
            os.replace(self._path, backup)
        except OSError as exc:
            log.error("settings: %s is broken and could not be moved aside (%s); not overwriting it", self._path, exc)
            return False
        log.error("settings: %s was not readable; kept as %s, starting from the defaults", self._path, backup)
        self.broken_backup = backup
        return True

    def _write(self, settings: CompanionSettings) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_name(self._path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(dump_settings(settings))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, self._path)

    def save(self, settings: CompanionSettings) -> None:
        """Persist (raises OSError, or PermissionError when the file is read-only)."""
        with self._lock:
            if self._read_only:
                raise PermissionError("settings file was written by a newer version")
            settings = normalized(settings)
            # The client key is ours to keep: a UI round trip must not drop it.
            if not settings.client_key:
                settings = replace(settings, client_key=self._settings.client_key)
            self._write(settings)
            self._settings = settings

    def update_cached(self, settings: CompanionSettings) -> None:
        """Replace the in-memory copy without writing (e.g. detected values on a read-only file)."""
        with self._lock:
            self._settings = normalized(settings)
