"""Talking straight to one conversation, with conversations that are not real."""

import pytest

from app.companion.live.direct import Direct


class Fake:
    on = True

    def __init__(self) -> None:
        self.sent: list[tuple[str, str]] = []

    def titles(self) -> list[tuple[str, str]]:
        return [("1", "Site da padaria"), ("2", "Relatório de vendas")]

    def send(self, conversation: str, title: str, text: str) -> None:
        self.sent.append((conversation, text))


@pytest.mark.parametrize(
    ("language", "start", "back"),
    [
        ("pt-BR", "Fala direto com a conversa do site da padaria.", "Volta para a Ruby."),
        ("en", "Talk directly to the conversation site da padaria", "Back to Ruby"),
        ("es", "Habla directo con site da padaria", "Vuelve con Ruby"),
        ("ru", "Говори напрямую с site da padaria", "Назад к Ruby"),
        ("zh", "直接和 site da padaria 对话", "回到Ruby"),
    ],
)
def test_every_word_goes_to_it_until_they_come_back(language: str, start: str, back: str) -> None:
    fake = Fake()
    direct = Direct(fake, lambda: language, lambda: "Ruby")
    assert direct.take("bom dia") is None

    assert "Site da padaria" in str(direct.take(start))
    assert direct.take("pode publicar, sim!") is not None
    assert fake.sent == [("1", "pode publicar, sim!")]
    assert direct.take(back) is not None
    assert direct.title == ""
    assert direct.take("obrigado") is None


def test_an_unknown_title_sends_nothing() -> None:
    fake = Fake()
    direct = Direct(fake, lambda: "pt", lambda: "Ruby")
    assert "título" in str(direct.take("fala direto com a conversa do foguete"))
    assert direct.title == ""
    assert not fake.sent


def test_with_claude_code_off_nothing_is_taken() -> None:
    fake = Fake()
    fake.on = False
    assert Direct(fake, lambda: "pt", lambda: "Ruby").take("fala direto com o site da padaria") is None
