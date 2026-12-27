"""What can be chosen in the settings of the live conversation, in words, as QML reads it."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import TypedDict, get_args

from app.companion import choice_labels
from app.companion.choice_labels import assistant_model_labels, dictation_language_labels
from app.companion.contract import AssistantPermission, LiveLanguage, LiveLook, LiveSpeech, LiveVoice
from app.companion.live.voices import VOICES, voices_of
from app.companion.ui import texts
from app.i18n import _
from app.modelstore.catalog import PACKS, PackId
from app.protocol.live import Patience


class Option(TypedDict):
    value: object
    name: str
    note: str


class VoiceOption(TypedDict):
    value: LiveVoice
    name: str
    depth: float  # its place, from the first of the list (0) to the last (1)


def options[K: str](labels: Mapping[K, str], notes: Mapping[K, str] | None = None) -> list[Option]:
    notes = notes or {}
    return [Option(value=value, name=name, note=notes.get(value, "")) for value, name in labels.items()]


def languages() -> list[Option]:
    names = dictation_language_labels()
    return options({language: names[language] for language in get_args(LiveLanguage)})


def interface_languages() -> list[Option]:
    return options({**texts.language_labels(), "auto": _("The same as Windows")})


def looks() -> list[Option]:
    names: dict[LiveLook, str] = {
        "window": _("In a window"),
        "floating": _("Small, on the taskbar"),
    }
    return options(names)


def patiences() -> list[Option]:
    names: dict[Patience, str] = {"quick": _("Quick"), "balanced": _("Balanced"), "patient": _("Patient")}
    notes: dict[Patience, str] = {
        "quick": _("I answer as soon as you stop. A long pause may sound like the end."),
        "balanced": _("I tell a pause from the end of what you are saying."),
        "patient": _("I wait a little longer. Good for thinking aloud."),
    }
    return options(names, notes)


def models() -> list[Option]:
    return options(assistant_model_labels())


def permissions() -> list[Option]:
    names: dict[AssistantPermission, str] = {
        "default": _("Ask always"),
        "acceptEdits": _("Edit files alone"),
        "bypassPermissions": _("Never ask"),
    }
    notes: dict[AssistantPermission, str] = {
        "default": _("Before every change I ask you, aloud."),
        "acceptEdits": _("I change files alone. For the rest I ask you, aloud."),
        "bypassPermissions": _("Full access, without asking. Only for who knows the risk."),
    }
    return options(names, notes)


def personalities() -> list[Option]:
    return options(choice_labels.personality_source_labels())


def dictation_bars() -> list[Option]:
    return options(texts.dictation_bar_labels())


def recognizers(language: str) -> list[Option]:
    """The ones that understand `language`."""
    names: dict[LiveSpeech, str] = {
        "auto": _("Automatic"),
        "stt-quality": _("Most accurate"),
        "stt-eu-light": _("Lighter"),
        "stt-pt-light": _("Lighter, only Portuguese"),
        "stt-zh": _("Chinese, Japanese and Korean"),
    }
    able = {pack: name for pack, name in names.items() if pack == "auto" or language in PACKS[pack].languages}
    return options(
        able, {pack: _("The best one for this computer") if pack == "auto" else _pack_note(pack) for pack in able}
    )


def _pack_note(pack: PackId) -> str:
    known = PACKS[pack]
    note = _("{size} to download, {memory} MB of memory").format(
        size=size(known.download_bytes), memory=known.memory_mb
    )
    return f"{note}. {_('Not for commercial use.')}" if known.noncommercial else note


def pack_words(pack: PackId) -> tuple[str, str]:
    """The name of a pack and what it is for."""
    if pack == "core":
        return _("Attention"), _("Notices when you speak, when you finish and when you call")
    if pack == "voice":
        return _("Voice"), _("Speaks, in ten voices")
    if pack == "voice-pt":
        return _("Voice"), _("Speaks Portuguese, the way it is spoken in Brazil")
    return _("Hearing"), _("Turns what you say into text")


def voices(language: str) -> list[VoiceOption]:
    """The ones that speak it: from the highest to the deepest, or, of one person, from the liveliest to the calmest."""
    able = voices_of(language)
    if _one_person(language):
        moods = _moods()
        return [
            VoiceOption(value=voice, name=name, depth=at / (len(moods) - 1))
            for at, (voice, name) in enumerate(moods.items())
        ]
    heights = {voice: math.log(VOICES[voice].pitch) for voice in able}
    high, low = max(heights.values()), min(heights.values())
    return [
        VoiceOption(value=voice, name=_("Voice {number}").format(number=voice), depth=(high - height) / (high - low))
        for voice, height in sorted(heights.items(), key=lambda pair: -pair[1])
    ]


def voice_ends(language: str) -> list[str]:
    """What the list of voices goes from and to."""
    return [_("Livelier"), _("Calmer")] if _one_person(language) else [_("Higher"), _("Deeper")]


def _one_person(language: str) -> bool:
    return set(voices_of(language)) == set(_moods())


def _moods() -> dict[LiveVoice, str]:
    """The same voice from Brazil in each of its manners, the liveliest first."""
    return {
        "beatriz-lively": _("Beatriz, lively"),
        "beatriz": _("Beatriz"),
        "beatriz-calm": _("Beatriz, calm"),
    }


def size(count: int) -> str:
    megabytes = count / 1_000_000
    if megabytes >= 1000:
        return _("{size} GB").format(size=f"{megabytes / 1000:.1f}")
    return _("{size} MB").format(size=max(1, round(megabytes)))


def progress(done: int, total: int, bytes_per_second: float) -> str:
    """How far a download is, and how long it still takes once that is known."""
    here = _("{done} of {total} MB").format(done=round(done / 1_000_000), total=max(1, round(total / 1_000_000)))
    if bytes_per_second <= 0 or done <= 0:
        return here
    seconds = (total - done) / bytes_per_second
    if seconds < 60:
        return f"{here}  ·  {_('less than a minute')}"
    return f"{here}  ·  {_('about {minutes} min').format(minutes=math.ceil(seconds / 60))}"
