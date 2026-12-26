"""Which models a machine gets, and the words that do not come from the model."""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from app import i18n
from app.companion.live import phrases
from app.companion.live.contract import LiveModels, LiveTrouble
from app.companion.live.models import Machine, ModelShelf, recognition, this_machine
from app.companion.live.phrases import SpokenPhrases, default_name
from app.modelstore.catalog import PACKS, PackId
from app.modelstore.downloader import Progress

SMALL, BIG = Machine(4, 4), Machine(16, 8)


def test_the_machine_decides_unless_the_person_does() -> None:
    assert recognition("auto", "pt", BIG) == "stt-quality"
    assert recognition("auto", "es", SMALL) == "stt-eu-light"
    assert recognition("auto", "pt", SMALL) == "stt-quality"  # nothing smaller is free for everyone
    assert recognition("auto", "zh", SMALL) == "stt-zh"
    assert recognition("stt-quality", "pt", SMALL) == "stt-quality"
    assert recognition("stt-pt-light", "en", BIG) == "stt-quality"  # it only knows Portuguese


def test_what_is_only_free_for_personal_use_is_never_picked_by_itself() -> None:
    languages = ("pt", "en", "es", "ru", "zh")
    assert "stt-pt-light" not in {recognition("auto", language, m) for language in languages for m in (SMALL, BIG)}


def test_this_machine_has_memory_and_cores() -> None:
    machine = this_machine()
    assert machine.memory_gb > 0.5 and machine.cores >= 1


class Shelf:
    """A shelf whose downloads are played by the test."""

    def __init__(self, root: Path) -> None:
        self.tasks: queue.Queue[Callable[[], None]] = queue.Queue()
        self.views: list[LiveModels] = []
        self.go = threading.Event()
        self.shelf = ModelShelf(root, self.tasks.put, self.views.append, fetch=self._fetch)

    def _fetch(self, packs: Sequence[PackId], told: Callable[[Progress], None], cancel: threading.Event) -> None:
        told(Progress(packs[0], 10, 100, 5.0, "downloading"))
        self.go.wait(2)
        if cancel.is_set():
            raise RuntimeError("somebody pulled the plug")

    def runs(self) -> None:
        self.tasks.get(timeout=2)()


def test_a_download_is_followed_and_only_one_runs(tmp_path: Path) -> None:
    desk = Shelf(tmp_path)
    desk.shelf.install()  # nothing is wanted yet
    assert desk.views == []

    desk.shelf.want(("voice", "core"))
    assert desk.shelf.view.download_bytes == PACKS["voice"].download_bytes + PACKS["core"].download_bytes
    desk.shelf.install()
    desk.shelf.install()
    desk.runs()
    assert desk.shelf.view.progress == Progress("voice", 10, 100, 5.0, "downloading")

    desk.go.set()
    desk.runs()
    assert desk.shelf.view.progress is None
    assert desk.shelf.view.missing == ("voice", "core")  # nothing really arrived
    assert desk.tasks.empty()


def test_a_download_that_breaks_does_not_wait_for_ever(tmp_path: Path) -> None:
    desk = Shelf(tmp_path)
    desk.shelf.want(("voice",))
    desk.shelf.install()
    desk.shelf.cancel()
    desk.go.set()
    desk.runs()
    desk.runs()

    assert (desk.shelf.view.progress, desk.shelf.view.trouble) == (None, "server")


# --- the words ---------------------------------------------------------------------------------


def test_the_words_are_in_the_language_of_the_conversation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(phrases, "translator", lambda language: lambda text: f"{language}: {text}")
    assert SpokenPhrases(lambda: "es", lambda: "Pipoca").sample() == "es: Hi! I'm Pipoca, and this is my voice."
    assert default_name("es") == "es: Ruby"


def test_it_does_not_say_the_same_thing_twice_in_a_row() -> None:
    words = SpokenPhrases(lambda: "en", lambda: "Ruby", pick=lambda options: options[0])
    said = [words.filler() for _ in range(6)]

    assert all(one != other for one, other in zip(said, said[1:], strict=False))


@pytest.mark.parametrize("trouble", ["no_cli", "signed_out", "limit", "offline", "broken"])
def test_every_trouble_has_words(trouble: LiveTrouble) -> None:
    words = SpokenPhrases(lambda: "en", lambda: "Ruby")
    assert words.trouble(trouble).endswith((".", "?"))


def test_a_translator_does_not_change_the_interface() -> None:
    before = i18n.active_language()
    assert i18n.translator("en")("Cancel") == "Cancel"
    assert i18n.translator("pt-BR") is i18n.translator("pt-BR")
    assert i18n.translator("xx")("Cancel") == "Cancel"
    assert i18n.active_language() == before
