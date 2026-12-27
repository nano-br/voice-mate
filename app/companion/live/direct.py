"""Talking straight to one Claude Code conversation: every word goes to it as it was said, until the person comes back.

No model decides this: the phrases are matched here, so that it is instant and nothing is reworded on the way.
"""

from __future__ import annotations

from collections.abc import Callable
from difflib import SequenceMatcher
from typing import Final, Protocol

from app.companion.assistant.commands import normalize

_START: Final = {
    "pt": ("fala direto com", "falar direto com", "fale direto com", "quero falar direto com"),
    "en": ("talk directly to", "talk directly with", "talk straight to", "talk straight with"),
    "es": ("habla directo con", "habla directamente con", "hablar directo con", "hablar directamente con"),
    "ru": ("говори напрямую с", "поговорить напрямую с", "напрямую с"),
    "zh": ("直接和", "直接跟"),
}
_BACK: Final = {
    "pt": (
        "volta para {name}",
        "volta pra {name}",
        "volta para a {name}",
        "volta pra a {name}",
        "voltar para a {name}",
    ),
    "en": ("back to {name}",),
    "es": ("vuelve con {name}", "vuelve a {name}", "volver con {name}"),
    "ru": ("вернись к {name}", "назад к {name}"),
    "zh": ("回到{name}",),
}
_NOISE: Final = ("a conversa", "conversa", "the conversation", "conversation", "la conversacion", "conversacion",
                 "разговором", "чатом", "对话")  # fmt: skip
_SAID: Final = {
    "started": {
        "pt": "Agora você fala direto com {title}. Para voltar, diga: volta para {name}.",
        "en": "Now you are talking straight to {title}. To come back, say: back to {name}.",
        "es": "Ahora hablas directo con {title}. Para volver, di: vuelve con {name}.",
        "ru": "Теперь вы говорите напрямую с {title}. Чтобы вернуться, скажите: назад к {name}.",
        "zh": "现在你直接和{title}对话。要回来，请说：回到{name}。",
    },
    "back": {"pt": "Voltei.", "en": "I am back.", "es": "He vuelto.", "ru": "Я вернулась.", "zh": "我回来了。"},
    "sent": {"pt": "Enviado.", "en": "Sent.", "es": "Enviado.", "ru": "Отправлено.", "zh": "已发送。"},
    "unknown": {
        "pt": "Não sei qual conversa é essa. Diga o título de novo.",
        "en": "I do not know which conversation that is. Say its title again.",
        "es": "No sé qué conversación es. Di el título otra vez.",
        "ru": "Не знаю, какой это разговор. Назовите его ещё раз.",
        "zh": "我不确定是哪个对话，请再说一次标题。",
    },
}
_ENOUGH: Final = 0.75


class Conversations(Protocol):
    @property
    def on(self) -> bool: ...

    def titles(self) -> list[tuple[str, str]]: ...

    def send(self, conversation: str, title: str, text: str) -> None: ...


class Direct:
    def __init__(self, claude: Conversations, language: Callable[[], str], name: Callable[[], str]) -> None:
        self._claude = claude
        self._language = language
        self._name = name
        self._to: tuple[str, str] | None = None

    @property
    def title(self) -> str:
        return self._to[1] if self._to else ""

    def leave(self) -> None:
        self._to = None

    def take(self, text: str) -> str | None:
        """The words to answer with when this was not for the companion; None when it was."""
        if not self._claude.on:
            self._to = None
            return None
        language = self._language()[:2]
        said = _compact(text)
        if self._to is not None:
            if _calls_back(said, _BACK.get(language, _BACK["en"]), _compact(self._name())):
                self._to = None
                return self._words("back", language)
            self._claude.send(*self._to, text)
            return self._words("sent", language)
        for phrase in _START.get(language, _START["en"]):
            if said.startswith(_compact(phrase)):
                self._to = self._find(_after(text, phrase))
                return self._words("started" if self._to else "unknown", language)
        return None

    def _find(self, query: str) -> tuple[str, str] | None:
        """The one conversation whose title is that, and no other one nearly as much."""
        if not query:
            return None
        scored = []
        for conversation, title in self._claude.titles():
            known = normalize(title)
            score = 1.0 if f" {query} " in f" {known} " else SequenceMatcher(None, query, known).ratio()
            scored.append((score, conversation, title))
        scored.sort(key=lambda item: item[0], reverse=True)
        if not scored or scored[0][0] < _ENOUGH or (len(scored) > 1 and scored[1][0] >= scored[0][0] - 0.1):
            return None
        return scored[0][1], scored[0][2]

    def _words(self, key: str, language: str) -> str:
        words = _SAID[key]
        return words.get(language, words["en"]).format(title=self.title, name=self._name())


def _calls_back(said: str, phrases: tuple[str, ...], name: str) -> bool:
    """The name is matched loosely: speech recognition writes "Ruby" or "Rubi" as it likes."""
    for phrase in phrases:
        opening = _compact(phrase.replace("{name}", ""))
        heard = said[len(opening) : len(opening) + len(name)]
        if said.startswith(opening) and SequenceMatcher(None, heard, name).ratio() >= 0.7:
            return True
    return False


def _compact(text: str) -> str:
    return normalize(text).replace(" ", "")


def _after(text: str, phrase: str) -> str:
    """What was said after the phrase, without the words that only say it is a conversation."""
    said = normalize(text)
    wanted = _compact(phrase)
    taken, at = "", 0
    while at < len(said) and len(taken) < len(wanted):
        taken += said[at].strip()
        at += 1
    rest = said[at:].strip()
    for noise in _NOISE:
        for opening in (f"{noise} do ", f"{noise} da ", f"{noise} de ", f"{noise} "):
            if rest.startswith(opening):
                return rest[len(opening) :].strip()
        rest = rest.removesuffix(noise).strip()
    return rest
