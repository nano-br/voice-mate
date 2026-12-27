"""The words for a setting the companion just changed of itself."""

from __future__ import annotations

from app.companion.assistant.settings_catalog import live_spec
from app.companion.live.contract import Adjusted
from app.companion.ui.live import choices
from app.i18n import _


def words(change: Adjusted, language: str) -> str:
    item = live_spec(change.key)
    if item is None:
        return ""
    value = _value(change, language)
    if change.undone:
        return _("Back to {setting}: {value}").format(setting=item.label(), value=value)
    return f"{item.label()}: {value}"


def _value(change: Adjusted, language: str) -> str:
    item = live_spec(change.key)
    assert item is not None
    if item.type == "bool":
        return _("On") if change.value == "on" else _("Off")
    if item.type == "number":
        return f"{change.value}%"
    named: dict[str, list[choices.Option]] = {
        "live.language": choices.languages(),
        "live.look": choices.looks(),
        "live.patience": choices.patiences(),
        "live.model": choices.models(),
        "live.task_model": choices.models(),
    }
    listed = [(option["value"], option["name"]) for option in named.get(change.key, [])]
    if change.key == "live.voice":
        listed = [(voice["value"], voice["name"]) for voice in choices.voices(language)]
    return next((name for value, name in listed if value == change.value), change.value)
