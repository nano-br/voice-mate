"""The companion changes settings of VoiceMate when the person asks: apply, remember how it was, go back."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace

from app.companion.assistant.settings_catalog import LIVE_SPECS, Refusal, live_change, live_spec, live_value
from app.companion.contract import CompanionSettings, LiveSettings
from app.companion.live.contract import Adjusted

UNDO = "undo"
_REMEMBERED = 20


Apply = Callable[[CompanionSettings], list[str]]


class Adjuster:
    def __init__(
        self,
        settings: Callable[[], CompanionSettings],
        apply: Apply | None,
        changed: Callable[[Adjusted], None] = lambda _: None,
    ) -> None:
        self._settings = settings
        self._apply = apply
        self._changed = changed
        self._past: list[tuple[str, object]] = []  # key and the value it had
        self._number = 0
        self.applied: LiveSettings | None = None  # as the last change of ours left them

    def ask(self, key: str, value: str) -> str:
        """Does it. Returns why it was not done, in English for the talker, or nothing."""
        if key == UNDO:
            return self.undo()
        settings = self._settings()
        new = live_change(settings, key, value)
        if isinstance(new, Refusal):
            item = live_spec(key)
            if item is None:
                return f"{key} is not a setting you can change"
            takes = "|".join(item.values) or (f"{item.range[0]} to {item.range[1]}" if item.range else "")
            return f"{key} cannot be {value!r}" + (f": it takes {takes}" if takes else "")
        item = live_spec(key)
        assert item is not None
        if item.get(new) == item.get(settings):
            return f"{key} already is {live_value(item, settings)}"
        old = getattr(settings.live, key.removeprefix("live."))
        if why := self._write(new):
            return why
        self._past = [*self._past[-_REMEMBERED + 1 :], (key, old)]
        self._tell(key, live_value(item, new))
        return ""

    def undo(self) -> str:
        if not self._past:
            return "there is no change of yours to undo"
        key, old = self._past[-1]
        settings = self._settings()
        new = replace(settings, live=replace(settings.live, **{key.removeprefix("live."): old}))  # type: ignore[arg-type]
        if why := self._write(new):
            return why
        self._past.pop()
        item = next(spec for spec in LIVE_SPECS if spec.key == key)
        self._tell(key, live_value(item, new), undone=True)
        return ""

    def _write(self, new: CompanionSettings) -> str:
        if self._apply is None:
            return "settings cannot be changed from here"
        self.applied = new.live
        errors = self._apply(new)
        return " ".join(errors)

    def _tell(self, key: str, value: str, undone: bool = False) -> None:
        self._number += 1
        self._changed(Adjusted(self._number, key, value, undone))
