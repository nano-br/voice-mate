"""Recording the phrase that calls the assistant, and keeping it."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.companion.live import wakewords
from app.companion.live.wakewords import TAKES, PhraseBook, PhraseRecorder, RecordingView
from app.protocol.live import Enroll, Message, Take, TakeVerdict, WakePhrase


class RecorderBench:
    def __init__(self) -> None:
        self.sent: list[Message] = []
        self.views: list[RecordingView] = []
        self.recorder = PhraseRecorder(self.sent.append, self.views.append)
        self.recorder.prepare()
        assert self.recorder.view.phase == "opening"
        self.recorder.listen()

    @property
    def last(self) -> Enroll:
        message = self.sent[-1]
        assert isinstance(message, Enroll)
        return message

    def says(self, heard: str = "Oi, Rubi.", verdict: TakeVerdict = "good") -> None:
        number = len(self.last.takes) + 1
        self.recorder.take(Take(self.last.phrase, verdict, f"take{number}", heard, 0.9, 0.8, 0.3 + number / 100))


def test_a_phrase_is_said_a_few_times() -> None:
    bench = RecorderBench()
    assert bench.last.action == "start"
    bench.says()
    assert bench.last.takes == ("take1",)  # the next one is compared with it
    assert bench.recorder.view == RecordingView("listening", 1, verdict="good", heard="Oi, Rubi.", name="Oi, Rubi")
    for heard in ("Oi, Ruby.", "Oi, Rubi!", ""):
        bench.says(heard)
    assert bench.recorder.view.phase == "complete"

    kept: list[WakePhrase] = []
    assert bench.recorder.save("  Oi,  Rubi ", kept.append)
    [phrase] = kept
    assert (phrase.name, phrase.takes) == ("Oi, Rubi", ("take1", "take2", "take3", "take4"))
    assert phrase.heard == ("Oi, Rubi.", "Oi, Ruby.", "Oi, Rubi!", "")
    assert phrase.threshold == pytest.approx(0.34)
    assert not bench.recorder.open


def test_a_phrase_that_cannot_be_written_is_not_recorded_again() -> None:
    bench = RecorderBench()
    for _ in range(TAKES):
        bench.says()

    def full(_phrase: WakePhrase) -> None:
        raise OSError("no space left")

    with pytest.raises(OSError, match="no space"):
        bench.recorder.save("Oi, Rubi", full)
    assert (bench.recorder.view.phase, bench.recorder.view.unsaved) == ("complete", True)

    kept: list[WakePhrase] = []
    assert bench.recorder.save("Oi, Rubi", kept.append)
    assert [phrase.takes for phrase in kept] == [("take1", "take2", "take3", "take4")]
    assert bench.recorder.view == RecordingView()


def test_a_bad_take_is_said_again() -> None:
    bench = RecorderBench()
    bench.says()
    bench.says(verdict="too_quiet")

    assert (bench.recorder.view.takes, bench.recorder.view.verdict) == (1, "too_quiet")
    assert bench.last.takes == ("take1",)
    assert len(bench.sent) == 3


def test_it_waits_when_nobody_speaks() -> None:
    bench = RecorderBench()
    bench.says("", "nothing_heard")
    assert bench.recorder.view.phase == "paused"
    assert len(bench.sent) == 1

    bench.recorder.listen()
    assert bench.recorder.view.phase == "listening"
    assert len(bench.sent) == 2


def test_giving_up() -> None:
    bench = RecorderBench()
    old = bench.last.phrase
    bench.recorder.cancel()
    bench.recorder.cancel()
    assert [message.action for message in bench.sent if isinstance(message, Enroll)] == ["start", "cancel"]
    assert not bench.recorder.save("x", lambda _phrase: None)

    bench.recorder.prepare()
    bench.recorder.listen()
    bench.recorder.take(Take(old, "good", "late"))
    assert bench.recorder.view.takes == 0


def test_the_suggested_name_is_what_was_understood_most() -> None:
    bench = RecorderBench()
    for heard in ("Oi, Rubi", "Oi Ruby.", "Oi, Rubi!", "Hoje")[:TAKES]:
        bench.says(heard)

    kept: list[WakePhrase] = []
    assert bench.recorder.save("", kept.append)
    assert [phrase.name for phrase in kept] == ["Oi, Rubi"]


def test_the_phrases_are_kept(tmp_path: Path) -> None:
    path = tmp_path / "phrases" / "wake.json"
    book = PhraseBook(path)
    assert book.phrases == ()
    first, second = WakePhrase("a", "Oi, Rubi", ("t",), ("oi rubi",), 0.35), WakePhrase("b", "Ei", ("t",))
    book.add(first)
    book.add(second)
    book.rename("a", " Olá,  Rubi ")
    book.rename("a", "  ")
    assert PhraseBook(path).phrases == (WakePhrase("a", "Olá, Rubi", ("t",), ("oi rubi",), 0.35), second)

    book.add(first)  # recorded again
    book.remove("b")
    assert PhraseBook(path).phrases == (first,)


def test_a_broken_file_is_set_aside(tmp_path: Path) -> None:
    path = tmp_path / "wake.json"
    path.write_text('{"phrases": [{"id": "a", "name": "x", "takes": []}]}', encoding="utf-8")

    book = PhraseBook(path)
    assert book.phrases == ()
    (aside,) = tmp_path.iterdir()
    assert aside.name.startswith("wake.json.broken-")  # what the uninstaller looks for

    book.add(WakePhrase("b", "Ei", ("t",)))
    assert len(list(tmp_path.iterdir())) == 2


def test_phrases_that_cannot_be_read_now_are_not_written_over(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path, held = tmp_path / "wake.json", True
    old, new = WakePhrase("a", "Oi, Rubi", ("t",)), WakePhrase("b", "Ei", ("t",))
    PhraseBook(path).add(old)
    read = Path.read_text

    def read_text(self: Path, encoding: str = "utf-8") -> str:
        if held:
            raise PermissionError("in use")
        return read(self, encoding=encoding)

    monkeypatch.setattr(Path, "read_text", read_text)
    book = PhraseBook(path)
    assert book.phrases == ()
    with pytest.raises(PermissionError):
        book.add(new)

    held = False
    assert book.phrases == (old,)  # nobody has to change them for that
    book.add(new)
    assert book.phrases == PhraseBook(path).phrases == (old, new)


def test_a_phrase_that_was_not_kept_is_not_there(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    book = PhraseBook(tmp_path / "wake.json")

    def full(*_paths: object) -> None:
        raise OSError("no space left")

    monkeypatch.setattr(wakewords.os, "replace", full)
    with pytest.raises(OSError, match="no space"):
        book.add(WakePhrase("a", "Oi, Rubi", ("t",)))
    assert book.phrases == ()
