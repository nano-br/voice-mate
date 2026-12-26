"""The first word of an answer, which is heard at once.

Between the last word of the person and the first one of the assistant there are two waits: the model has to write,
and the voice has to be made. People fill them without noticing, with a word or two that say nothing yet and
everything about how the answer is going to be ("Claro!", "Poxa,"). The model chooses it (prompts.py) and the engine
has its sound ready (app/light/speaking/ready.py): while it is heard, the rest is written and made.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Final

from app.protocol.live import Mood, ShortSaying

# In the mood each one is usually said in. Sure of itself: none of them hesitates.
_OPENERS: Final[Mapping[str, Mapping[Mood, str]]] = {
    "pt": {
        "": "Olha, | Então, | Bom, | Ah, | Sim, | Não, | Certo, | Pois é,",
        "happy": "Claro! | Boa! | Oi! | Opa! | Que bom! | Que legal! | Deixa comigo! | Com certeza! | Boa ideia! | Combinado!",
        "curious": "Boa pergunta!",
        "surprised": "Nossa!",
        "sorry": "Poxa,",
        "proud": "Pronto! | Achei!",
        "calm": "Entendi.",
    },
    "en": {
        "": "Well, | So, | Oh, | Right, | Yes, | No, | Okay, | Look,",
        "happy": "Sure! | Nice! | Hi! | Hey! | That's great! | I'm on it! | Of course! | Good idea! | Absolutely! | Deal!",
        "curious": "Good question!",
        "surprised": "Wow!",
        "sorry": "Oh no,",
        "proud": "Done! | Found it!",
        "calm": "I see.",
    },
    "es": {
        "": "Mira, | Pues, | Bueno, | Ah, | Sí, | No, | Vale, | Verás,",
        "happy": "¡Claro! | ¡Bien! | ¡Hola! | ¡Qué bien! | ¡Yo me encargo! | ¡Por supuesto! | ¡Buena idea! | ¡Perfecto! | ¡Hecho!",
        "curious": "¡Buena pregunta!",
        "surprised": "¡Vaya!",
        "sorry": "Ay,",
        "proud": "¡Listo! | ¡Lo encontré!",
        "calm": "Entiendo.",
    },
    "ru": {
        "": "Смотри, | Так, | Ну, | А, | Да, | Нет, | Хорошо, | Знаешь,",
        "happy": "Конечно! | Отлично! | Привет! | Как здорово! | Сейчас сделаю! | Хорошая идея! | Договорились! | С радостью!",
        "curious": "Хороший вопрос!",
        "surprised": "Ого!",
        "sorry": "Ой,",
        "proud": "Готово! | Есть!",
        "calm": "Понятно.",
    },
    "zh": {
        "": "嗯， | 其实， | 是的， | 不， | 好， | 那，",
        "happy": "好的！ | 当然！ | 你好！ | 太好了！ | 没问题！ | 交给我吧！ | 好主意！ | 一言为定！",
        "curious": "好问题！",
        "surprised": "哇！",
        "sorry": "唉，",
        "proud": "做好了！ | 找到了！",
        "calm": "明白。",
    },
}


def openers(language: str) -> tuple[ShortSaying, ...]:
    """None of them in a language that has no list: the answers just begin."""
    words = _OPENERS.get(language[:2].lower(), {})
    return tuple(ShortSaying(text.strip(), mood) for mood, some in words.items() for text in some.split("|"))


def opener_of(text: str, known: Sequence[str]) -> int:
    """How long the opener that begins `text` is, with the spaces before it; 0 when there is none, or not all of it
    yet."""
    said = text.lstrip()
    found = max((len(opener) for opener in known if said.startswith(opener)), default=0)
    return found + len(text) - len(said) if found else 0
