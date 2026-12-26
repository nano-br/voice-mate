"""The talker's stream, cut into what is said, noted and done."""

from __future__ import annotations

import pytest

from app.companion.live.notes import Note, Notebook
from app.companion.live.reply import Decided, NotesWritten, Part, Piece, ReplyReader, TaskAsked, speakable


def read(text: str, step: int = 3, openers: tuple[str, ...] = ()) -> list[Part]:
    """The parts of a stream that comes `step` letters at a time."""
    reader, parts = ReplyReader(openers), []
    for start in range(0, len(text), step):
        parts += reader.push(text[start : start + step])
    return parts + reader.finish()


@pytest.mark.parametrize("step", [1, 2, 7, 500])
def test_sentences_become_pieces_however_the_stream_is_cut(step: int) -> None:
    parts = read("Oi! Tudo bem sim, e com você? Me conta.", step)

    assert parts == [Piece("Oi!"), Piece("Tudo bem sim, e com você?"), Piece("Me conta.")]


def test_the_first_piece_may_end_at_a_comma_the_others_do_not() -> None:
    parts = read("Na segunda você tem médico às onze, então deixa o resto para depois. Na terça, só o relatório.")

    assert [part.text for part in parts if isinstance(part, Piece)] == [
        "Na segunda você tem médico às onze,",
        "então deixa o resto para depois.",
        "Na terça, só o relatório.",
    ]


def test_a_piece_is_ready_before_the_answer_ends() -> None:
    reader = ReplyReader()

    assert reader.push("Achei o contrato. Ele vence") == [Piece("Achei o contrato.")]


@pytest.mark.parametrize("step", [1, 2, 7, 500])
def test_a_first_word_whose_sound_is_ready_is_a_piece_on_its_own(step: int) -> None:
    parts = read("<happy> Olha, você tem médico às onze, e depois nada. Olha, eu iria.", step, ("Olha,", "Sim,"))

    assert parts == [
        Piece("Olha,", "happy", opens=True),
        Piece("você tem médico às onze,"),  # it is still the one somebody waits for
        Piece("e depois nada."),
        Piece("Olha, eu iria."),
    ]


def test_an_opener_is_a_piece_before_anything_comes_after_it() -> None:
    reader = ReplyReader(("Claro!", "Sim,"))

    assert reader.push("Clar") == []
    assert reader.push("o!") == [Piece("Claro!", opens=True)]


def test_the_mood_goes_with_the_sentence_after_it() -> None:
    parts = read("<curious>\nQual deles? <happy> Que bom!")

    assert parts == [Piece("Qual deles?", "curious"), Piece("Que bom!", "happy")]


def test_a_task_is_never_spoken() -> None:
    parts = read("Claro, já vou procurar. <task>Procurar o contrato\ne devolver a data.</task> Mais alguma coisa?")

    assert parts == [
        Piece("Claro, já vou procurar."),
        TaskAsked("Procurar o contrato e devolver a data."),
        Piece("Mais alguma coisa?"),
    ]


def test_a_task_the_stream_did_not_finish_is_still_a_task() -> None:
    assert read("Já vou. <task>Procurar o contrato") == [Piece("Já vou."), TaskAsked("Procurar o contrato")]


def test_the_answer_to_what_a_task_asked() -> None:
    assert read("Já vou fazer. <allow 2>") == [Piece("Já vou fazer."), Decided(2, True)]
    assert read("<deny 13> Tá, não mexo.") == [Decided(13, False), Piece("Tá, não mexo.")]
    assert read("Pode <allow> sim.") == [Piece("Pode sim.")]


def test_notes_at_the_end_of_an_answer() -> None:
    parts = read("Combinado. <note>+ reunião quinta às onze\n-1</note>")

    assert parts == [Piece("Combinado."), NotesWritten("+ reunião quinta às onze\n-1")]


def test_what_a_voice_cannot_say_is_left_out() -> None:
    assert speakable("**Pronto** 🎉, veja `main.py`") == "Pronto, veja main.py"
    assert speakable("https://example.com/a?b=c") == ""
    assert read("Um <b>teste</b> só. 👍") == [Piece("Um teste só.")]


def test_titles_and_dots_inside_a_word_do_not_end_a_sentence() -> None:
    assert read("Fale com o Dr. Silva sobre o main.py hoje.") == [Piece("Fale com o Dr. Silva sobre o main.py hoje.")]


def test_a_sentence_without_end_is_cut_at_a_comma() -> None:
    long = "uma coisa puxa a outra e mais outra, " * 12
    parts = read(long)

    assert len(parts) > 2
    assert all(isinstance(part, Piece) and len(part.text) <= 200 for part in parts)
    assert " ".join(part.text for part in parts if isinstance(part, Piece)) == long.strip()


def test_chinese_sentences_have_no_spaces() -> None:
    assert read("你好！今天是星期三。", 1) == [Piece("你好！"), Piece("今天是星期三。")]


# --- the notebook ------------------------------------------------------------------------------


def test_a_correction_rewrites_the_same_note() -> None:
    book = Notebook()
    book.write("+ organizar a semana\n+ segunda: médico às dez\n.")
    book.write("=2 segunda: médico às onze")

    assert book.notes == (
        Note(1, "organizar a semana"),
        Note(2, "segunda: médico às onze", before="segunda: médico às dez"),
    )


def test_a_note_taken_back_keeps_its_number() -> None:
    book = Notebook()
    book.write("+ um\n+ dois\n-1\n+ três\n=3 quatro")

    assert book.notes == (Note(2, "dois"), Note(3, "quatro", before="três"))


def test_the_talker_counts_from_the_list_it_was_told() -> None:
    book = Notebook()
    book.write("+ um\n+ dois\n+ três")
    book.remove(1)
    assert book.tell() == "1. dois\n2. três"

    book.write("=1 dois e meio\n+ quatro\n-3")
    assert book.notes == (Note(2, "dois e meio", before="dois"), Note(3, "três"))


def test_nothing_to_note() -> None:
    book = Notebook()

    book.write(".\n=9 nothing there\n-4\nI cannot answer yet")

    assert book.notes == ()


def test_the_same_note_twice_is_shown_once() -> None:
    book = Notebook()
    book.write("+ comprar pão\n+ Comprar pão\n+ comprar leite\n=2 comprar pão integral")

    assert book.notes == (
        Note(1, "comprar pão integral", before="comprar pão"),
        Note(2, "comprar leite"),
    )
