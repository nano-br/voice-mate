"""Verified, resumable model pack downloads.

Models are large and connections drop, so downloads resume with HTTP Range, every byte is hashed before a file
takes its final name, and the install marker is written last. Standard library only.
"""

import contextlib
import errno
import hashlib
import http.client
import json
import os
import shutil
import tarfile
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from email.message import Message
from pathlib import Path
from typing import IO, Final, Literal, Protocol

from app.modelstore.catalog import (
    MARKER_NAME,
    PACKS,
    ExtractedFile,
    ModelPack,
    PackArchive,
    PackFile,
    PackId,
    is_installed,
    pack_dir,
    pack_version,
)

Stage = Literal["downloading", "verifying", "extracting", "installed"]
DownloadErrorCode = Literal["offline", "server", "disk_full", "disk", "corrupted", "cancelled"]

USER_AGENT: Final = "VoiceMate"
READ_TIMEOUT_S: Final = 30.0
RETRY_DELAYS_S: Final = (1.0, 3.0, 8.0)
SPACE_MARGIN_BYTES: Final = 200 * 1024 * 1024
PROGRESS_INTERVAL_S: Final = 0.1
SPEED_WINDOW_S: Final = 5.0
_CHUNK: Final = 256 * 1024


@dataclass(frozen=True)
class Progress:
    pack: PackId
    done: int
    total: int
    bytes_per_second: float
    stage: Stage


class DownloadError(Exception):
    def __init__(self, code: DownloadErrorCode, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code: DownloadErrorCode = code
        self.detail = detail


class Response(Protocol):
    status: int
    headers: Message

    def read1(self, n: int = -1, /) -> bytes: ...

    def close(self) -> None: ...


Opener = Callable[[urllib.request.Request, float], Response]


def _urlopen(request: urllib.request.Request, timeout: float) -> Response:
    response: Response = urllib.request.urlopen(request, timeout=timeout)
    return response


def _free_bytes(path: Path) -> int:
    return shutil.disk_usage(path).free


@contextlib.contextmanager
def _disk_errors() -> Iterator[None]:
    try:
        yield
    except OSError as exc:
        code: DownloadErrorCode = "disk_full" if exc.errno == errno.ENOSPC else "disk"
        raise DownloadError(code, str(exc)) from exc


def write_marker(root: Path, pack: ModelPack) -> None:
    """Mark a pack as installed. Callers must have verified its files first."""
    folder = pack_dir(root, pack.id)
    temp = folder / f"{MARKER_NAME}.part"
    with _disk_errors():
        temp.write_text(json.dumps({"pack": pack.id, "version": pack_version(pack)}), encoding="utf-8")
        os.replace(temp, folder / MARKER_NAME)


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _part(path: Path) -> Path:
    return path.with_name(f"{path.name}.part")


class _Tracker:
    """Aggregated, throttled and never-decreasing progress over all the requested packs."""

    def __init__(self, total: int, on_progress: Callable[[Progress], None], clock: Callable[[], float]) -> None:
        self.total = total
        self.base = 0  # bytes of the items already finished
        self.current = 0  # bytes of the item in flight
        self.received = 0  # bytes actually read from the network, for the speed
        self._reported = 0
        self._on_progress = on_progress
        self._clock = clock
        self._last: float | None = None
        self._samples: deque[tuple[float, int]] = deque([(clock(), 0)])

    def finish_item(self, size: int) -> None:
        self.base += size
        self.current = 0

    def emit(self, pack: PackId, stage: Stage, *, force: bool = False) -> None:
        now = self._clock()
        if not force and self._last is not None and now - self._last < PROGRESS_INTERVAL_S:
            return
        self._last = now
        self._samples.append((now, self.received))
        while len(self._samples) > 2 and now - self._samples[0][0] > SPEED_WINDOW_S:
            self._samples.popleft()
        start, before = self._samples[0]
        speed = (self.received - before) / (now - start) if now > start else 0.0
        self._reported = max(self._reported, min(self.total, self.base + self.current))
        self._on_progress(Progress(pack, self._reported, self.total, speed, stage))


@dataclass(frozen=True)
class _Job:
    pack: PackId
    tracker: _Tracker
    cancel: threading.Event

    def check_cancel(self) -> None:
        if self.cancel.is_set():
            raise DownloadError("cancelled", f"install of {self.pack} cancelled")


class Downloader:
    def __init__(
        self,
        root: Path,
        *,
        packs: Mapping[PackId, ModelPack] = PACKS,
        opener: Opener = _urlopen,
        free_bytes: Callable[[Path], int] = _free_bytes,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.root = root
        self._packs = packs
        self._opener = opener
        self._free_bytes = free_bytes
        self._clock = clock

    def install(
        self, packs: Sequence[PackId], on_progress: Callable[[Progress], None], cancel: threading.Event
    ) -> None:
        """Blocking; run it on a worker thread. Raises ``DownloadError``."""
        wanted = [self._packs[p] for p in dict.fromkeys(packs)]
        tracker = _Tracker(sum(p.download_bytes for p in wanted), on_progress, self._clock)
        pending: list[ModelPack] = []
        for pack in wanted:
            if is_installed(self.root, pack.id, catalog=self._packs):
                tracker.finish_item(pack.download_bytes)
                tracker.emit(pack.id, "installed", force=True)
            else:
                pending.append(pack)
        if not pending:
            return
        self._check_space(pending)
        for pack in pending:
            job = _Job(pack.id, tracker, cancel)
            job.check_cancel()
            folder = pack_dir(self.root, pack.id)
            with _disk_errors():
                folder.mkdir(parents=True, exist_ok=True)
                (folder / MARKER_NAME).unlink(missing_ok=True)
            for item in pack.files:
                self._fetch(job, item, folder / item.name)
                tracker.finish_item(item.size)
            if pack.archive:
                self._install_archive(job, pack.archive, folder)
                tracker.finish_item(pack.archive.size)
            write_marker(self.root, pack)
            tracker.emit(pack.id, "installed", force=True)

    def remove(self, pack: PackId) -> None:
        folder = pack_dir(self.root, self._packs[pack].id)
        with _disk_errors():
            if folder.exists():
                # Marker first, so a partial removal never looks installed.
                (folder / MARKER_NAME).unlink(missing_ok=True)
                shutil.rmtree(folder)

    def _check_space(self, packs: Sequence[ModelPack]) -> None:
        needed = 0
        for pack in packs:
            folder = pack_dir(self.root, pack.id)
            for item in pack.files:
                needed += self._bytes_left(folder / item.name, item.size)
            if pack.archive:
                needed += self._bytes_left(folder / pack.archive.url.rsplit("/", 1)[-1], pack.archive.size)
                needed += sum(f.size for f in pack.archive.extracted if _size(folder / f.name) != f.size)
        with _disk_errors():
            self.root.mkdir(parents=True, exist_ok=True)
            free = self._free_bytes(self.root)
        if free < needed + SPACE_MARGIN_BYTES:
            raise DownloadError("disk_full", f"need {needed + SPACE_MARGIN_BYTES} bytes, {free} free")

    @staticmethod
    def _bytes_left(path: Path, size: int) -> int:
        if _size(path) == size:
            return 0
        return max(0, size - _size(_part(path)))

    def _matches(self, job: _Job, path: Path, item: PackFile | ExtractedFile) -> bool:
        if _size(path) != item.size or not path.is_file():
            return False
        job.tracker.emit(job.pack, "verifying")
        return self._hash_file(job, path).hexdigest() == item.sha256

    def _hash_file(self, job: _Job, path: Path) -> "hashlib._Hash":
        digest = hashlib.sha256()
        with _disk_errors(), path.open("rb") as stream:
            while chunk := stream.read(_CHUNK):
                job.check_cancel()
                digest.update(chunk)
        return digest

    def _fetch(self, job: _Job, item: PackFile, target: Path) -> None:
        if self._matches(job, target, item):
            return
        part = _part(target)
        failures = 0
        bad_hashes = 0
        while True:
            job.check_cancel()
            before = _size(part)
            try:
                digest = self._transfer(job, item, part)
            except (OSError, http.client.HTTPException) as exc:  # of the network: those of the disk have a name
                if _size(part) > before:  # it is going on: only attempts in vain count
                    failures = 0
                self._backoff(job, item, exc, failures)
                failures += 1
                continue
            job.tracker.emit(job.pack, "verifying")
            if digest == item.sha256:
                with _disk_errors():
                    os.replace(part, target)
                return
            with _disk_errors():
                part.unlink(missing_ok=True)
            bad_hashes += 1
            if bad_hashes > 1:
                raise DownloadError("corrupted", f"SHA-256 mismatch for {item.url}")

    def _backoff(self, job: _Job, item: PackFile, exc: Exception, failures: int) -> None:
        """Wait before the next attempt, or raise when the error is final."""
        code: DownloadErrorCode = "offline"
        retry = True
        if isinstance(exc, urllib.error.HTTPError):
            code = "server"
            retry = exc.code >= 500 or exc.code in (408, 429)
            exc.close()
        if not retry or failures >= len(RETRY_DELAYS_S):
            raise DownloadError(code, f"{item.url}: {exc}") from exc
        if job.cancel.wait(RETRY_DELAYS_S[failures]):
            job.check_cancel()

    def _transfer(self, job: _Job, item: PackFile, part: Path) -> str:
        """Complete ``part`` from the network and return the SHA-256 of what it holds."""
        have = _size(part)
        if have > item.size:
            with _disk_errors():
                part.unlink()
            have = 0
        digest = self._hash_file(job, part) if have else hashlib.sha256()
        job.tracker.current = have
        if have == item.size:
            return digest.hexdigest()

        response = self._open(item.url, have)
        if have and not self._resumes(response, have, item.size):
            if response.status == 206:  # a range we did not ask for: ask again for the whole file
                response.close()
                response = self._open(item.url, 0)
            have = 0
            digest = hashlib.sha256()
            job.tracker.current = 0
        try:
            with _disk_errors():
                stream: IO[bytes] = part.open("ab" if have else "wb")
            try:
                while have < item.size:
                    job.check_cancel()
                    chunk = response.read1(_CHUNK)
                    if not chunk:
                        raise ConnectionError(f"connection closed at {have} of {item.size} bytes")
                    with _disk_errors():
                        stream.write(chunk)
                    digest.update(chunk)
                    have += len(chunk)
                    job.tracker.current = min(have, item.size)
                    job.tracker.received += len(chunk)
                    job.tracker.emit(job.pack, "downloading")
            finally:
                with _disk_errors():  # what is still in the memory may not fit either
                    stream.close()
        finally:
            response.close()
        return digest.hexdigest() if have == item.size else ""

    def _open(self, url: str, offset: int) -> Response:
        headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
        try:
            return self._opener(urllib.request.Request(url, headers=headers), READ_TIMEOUT_S)
        except urllib.error.HTTPError as exc:
            if exc.code != 416 or not offset:
                raise
            exc.close()
            return self._open(url, 0)

    @staticmethod
    def _resumes(response: Response, offset: int, size: int) -> bool:
        content_range = response.headers.get("Content-Range", "")
        return response.status == 206 and content_range in (
            f"bytes {offset}-{size - 1}/{size}",
            f"bytes {offset}-{size - 1}/*",
        )

    def _install_archive(self, job: _Job, archive: PackArchive, folder: Path) -> None:
        name = archive.url.rsplit("/", 1)[-1]
        path = folder / name
        if not all(self._matches(job, folder / f.name, f) for f in archive.extracted):
            self._fetch(job, PackFile(name, archive.url, archive.size, archive.sha256), path)
            job.tracker.current = archive.size
            job.tracker.emit(job.pack, "extracting", force=True)
            try:
                self._extract(job, archive, path, folder)
            except DownloadError as exc:
                if exc.code == "corrupted":
                    path.unlink(missing_ok=True)
                raise
        with _disk_errors():
            path.unlink(missing_ok=True)
            _part(path).unlink(missing_ok=True)

    def _extract(self, job: _Job, archive: PackArchive, path: Path, folder: Path) -> None:
        """Stream the archive once, writing only the listed members (never ``extractall``)."""
        names = dict(archive.members)
        expected = {f.name: f for f in archive.extracted}
        try:
            with tarfile.open(path, mode="r|bz2") as tar:
                for member in tar:
                    job.check_cancel()
                    listed = member.name.removeprefix("./")
                    name = names.get(listed)
                    source = tar.extractfile(member) if name and member.isfile() else None
                    if name is None or source is None:
                        continue
                    self._write_member(job, source, expected[name], folder / name)
                    del names[listed]
                    if not names:
                        break
        except (tarfile.TarError, EOFError, OSError) as exc:
            # Disk errors were already turned into DownloadError, so this is a bad stream.
            raise DownloadError("corrupted", f"cannot read {path.name}: {exc}") from exc
        if names:
            raise DownloadError("corrupted", f"{path.name} lacks {', '.join(sorted(names))}")

    def _write_member(self, job: _Job, source: IO[bytes], item: ExtractedFile, target: Path) -> None:
        part = _part(target)
        digest = hashlib.sha256()
        with _disk_errors():
            stream: IO[bytes] = part.open("wb")
        with stream:
            while chunk := source.read(_CHUNK):
                job.check_cancel()
                with _disk_errors():
                    stream.write(chunk)
                digest.update(chunk)
                job.tracker.emit(job.pack, "extracting")
        if digest.hexdigest() != item.sha256:
            part.unlink(missing_ok=True)
            raise DownloadError("corrupted", f"SHA-256 mismatch for extracted {item.name}")
        with _disk_errors():
            os.replace(part, target)
