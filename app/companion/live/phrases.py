"""What the companion says without asking the model, in the language of the conversation."""

from __future__ import annotations

import random
from collections.abc import Callable, Sequence

from app.companion.live.contract import LiveTrouble
from app.companion.live.openers import openers
from app.i18n import translator
from app.protocol.live import ShortSaying


def default_name(language: str) -> str:
    _ = translator(language)
    return _("Ruby")


class SpokenPhrases:
    """`language` and `name` are asked each time: they are settings."""

    def __init__(
        self,
        language: Callable[[], str],
        name: Callable[[], str],
        pick: Callable[[Sequence[str]], str] = random.choice,
    ) -> None:
        self._language = language
        self._name = name
        self._pick = pick
        self._last = ""

    def greeting(self) -> str:
        return self._one_of(*self._greetings())

    def filler(self) -> str:
        return self._one_of(*self._fillers())

    def openers(self) -> tuple[str, ...]:
        return tuple(opener.text for opener in openers(self._language()))

    def ready(self) -> tuple[ShortSaying, ...]:
        """Everything that is worth having the sound of before it is needed, what is needed first before the rest."""
        greetings = (ShortSaying(text, "happy") for text in self._greetings())
        return *greetings, *(ShortSaying(text) for text in self._fillers()), *openers(self._language())

    def sample(self) -> str:
        """To choose the voice, and to hear whether the loudspeaker works."""
        _ = translator(self._language())
        return _("Hi! I'm {name}, and this is my voice.").format(name=self._name())

    def hello(self, person: str) -> str:
        """To hear how the voice says the name of the person."""
        _ = translator(self._language())
        return _("Hi, {name}! Am I saying your name right?").format(name=person)

    def trouble(self, trouble: LiveTrouble) -> str:
        _ = translator(self._language())
        match trouble:
            case "no_cli":
                return _("I can't find Claude Code on this computer. My window shows how to install it.")
            case "signed_out":
                return _("I'm not signed in to Claude. My window shows how to do it.")
            case "limit":
                return _("Your Claude plan has reached its limit for now. We can go on a little later.")
            case "offline":
                return _("I have no internet connection right now.")
            case _:
                return _("Something went wrong on my side. Can you say it again?")

    def _greetings(self) -> tuple[str, ...]:
        _ = translator(self._language())
        return _("Hi! What can I do for you?"), _("I'm here."), _("Hey! Go ahead.")

    def _fillers(self) -> tuple[str, ...]:
        _ = translator(self._language())
        return _("Hmm, let me see."), _("One moment."), _("Let me think.")

    def _one_of(self, *phrases: str) -> str:
        """Never the same one twice in a row."""
        self._last = self._pick([phrase for phrase in phrases if phrase != self._last])
        return self._last
