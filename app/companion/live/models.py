"""Which models a conversation uses on this machine, and bringing the ones that are missing."""

from __future__ import annotations

import logging
import os
import sys
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final, Literal

from app.companion.contract import LiveSpeech
from app.companion.live.contract import LiveModels
from app.companion.runtime import Task
from app.modelstore.catalog import PACKS, PackId, missing
from app.modelstore.downloader import Downloader, DownloadError, DownloadErrorCode, Progress

log = logging.getLogger(__name__)

# Below any of these the small recognizer leaves more room for everything else.
_ROOMY_GB: Final = 7.0
_ROOMY_CORES: Final = 4

Fetch = Callable[[Sequence[PackId], Callable[[Progress], None], threading.Event], None]


@dataclass(frozen=True)
class Machine:
    memory_gb: float
    cores: int

    @property
    def roomy(self) -> bool:
        return self.memory_gb >= _ROOMY_GB and self.cores >= _ROOMY_CORES


def this_machine() -> Machine:
    return Machine(_memory_bytes() / 2**30, os.cpu_count() or 2)


def recognition(choice: LiveSpeech, language: str, machine: Machine) -> PackId:
    """The pack that understands `language`: the chosen one if it can, else the best for the machine."""
    if choice != "auto" and language in PACKS[choice].languages:
        return choice
    if language in PACKS["stt-quality"].languages:
        small = PACKS["stt-eu-light"]
        return small.id if language in small.languages and not machine.roomy else "stt-quality"
    return "stt-zh"


class ModelShelf:
    def __init__(
        self,
        root: Path,
        post: Callable[[Task], None],
        changed: Callable[[LiveModels], None],
        *,
        fetch: Fetch | None = None,
    ) -> None:
        self._root = root
        self._post = post
        self._changed = changed
        self._fetch = fetch or Downloader(root).install
        self._download: threading.Event | None = None  # set, it cancels the one that is going on
        self.view = LiveModels()

    def want(self, packs: Sequence[PackId]) -> None:
        """What the settings ask for now."""
        absent = missing(self._root, packs)
        size = sum(PACKS[pack].download_bytes for pack in absent)
        self._show(replace(self.view, packs=tuple(packs), missing=absent, download_bytes=size))

    def install(self) -> None:
        packs = self.view.missing
        if self._download is not None or not packs:
            return
        cancel = self._download = threading.Event()
        begun = Progress(packs[0], 0, self.view.download_bytes, 0.0, "downloading")
        self._show(replace(self.view, progress=begun, trouble=""))
        threading.Thread(target=self._bring, args=(packs, cancel), name="live-models", daemon=True).start()

    def cancel(self) -> None:
        if self._download is not None:
            self._download.set()

    def _bring(self, packs: Sequence[PackId], cancel: threading.Event) -> None:
        trouble: DownloadErrorCode | Literal[""] = ""
        try:
            self._fetch(packs, lambda progress: self._post(lambda: self._moved(progress)), cancel)
        except DownloadError as error:
            log.warning("the models did not come: %s", error)
            trouble = error.code
        except Exception:  # noqa: BLE001 - the interface must not wait for ever
            log.exception("the models did not come")
            trouble = "server"
        self._post(lambda: self._ended(trouble))

    def _moved(self, progress: Progress) -> None:
        if self._download is None:
            return
        if progress.stage == "installed":  # what has arrived can be used
            self.view = replace(self.view, progress=progress)
            self.want(self.view.packs)
        else:
            self._show(replace(self.view, progress=progress))

    def _ended(self, trouble: DownloadErrorCode | Literal[""]) -> None:
        self._download = None
        self.view = replace(self.view, progress=None, trouble="" if trouble == "cancelled" else trouble)
        self.want(self.view.packs)

    def _show(self, view: LiveModels) -> None:
        self.view = view
        self._changed(view)


def _memory_bytes() -> int:
    if sys.platform != "win32":
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [
            ("size", ctypes.c_uint32),
            ("load", ctypes.c_uint32),
            *((name, ctypes.c_uint64) for name in ("total", "free", "page", "page_free", "own", "own_free", "more")),
        ]

    status = Status()
    status.size = ctypes.sizeof(status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return int(status.total)
