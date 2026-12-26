"""Model pack catalog and downloader, against a local HTTP server (no network)."""

import errno
import hashlib
import io
import re
import ssl
import tarfile
import threading
import urllib.request
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from app.modelstore import downloader as downloader_module
from app.modelstore.catalog import (
    PACKS,
    ExtractedFile,
    ModelPack,
    PackArchive,
    PackFile,
    PackId,
    is_installed,
    missing,
)
from app.modelstore.downloader import Downloader, DownloadError, Progress

BIG = bytes(range(256)) * 8192  # 2 MiB


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.files: dict[str, bytes] = {}
        self.requests: list[tuple[str, str | None, str | None]] = []
        self.honor_range = True
        self.fail_next = 0
        self.truncate_next: int | None = None
        self.cuts: list[int] = []  # how much of each of the next answers arrives

    def url(self, name: str) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/{name}"


class Handler(BaseHTTPRequestHandler):
    server: Server

    def log_message(self, *args: object) -> None:
        pass

    def do_GET(self) -> None:  # noqa: N802
        server = self.server
        requested = self.headers.get("Range")
        server.requests.append((self.path, requested, self.headers.get("User-Agent")))
        if server.fail_next:
            server.fail_next -= 1
            self.send_error(503)
            return
        data = server.files[self.path[1:]]
        start = 0
        if requested and server.honor_range:
            start = int(requested.removeprefix("bytes=").rstrip("-"))
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        else:
            self.send_response(200)
        body = data[start:]
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if server.truncate_next is not None:
            body, server.truncate_next = body[: server.truncate_next], None
        if server.cuts:
            body = body[: server.cuts.pop()]
        self.wfile.write(body)


@pytest.fixture
def server() -> Iterator[Server]:
    instance = Server()
    thread = threading.Thread(target=instance.serve_forever, daemon=True)
    thread.start()
    yield instance
    instance.shutdown()
    instance.server_close()


@pytest.fixture(autouse=True)
def fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(downloader_module, "RETRY_DELAYS_S", (0.0, 0.0, 0.0))
    monkeypatch.setattr(downloader_module, "_CHUNK", 64 * 1024)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def make_pack(pack_id: PackId, files: tuple[PackFile, ...] = (), archive: PackArchive | None = None) -> ModelPack:
    return ModelPack(pack_id, files, archive, "MIT", "https://example.org", "https://example.org", 1, ())


def file_pack(server: Server, data: bytes = BIG, digest: str | None = None) -> dict[PackId, ModelPack]:
    server.files["model.bin"] = data
    entry = PackFile("model.bin", server.url("model.bin"), len(data), digest or sha(data))
    return {"core": make_pack("core", (entry,))}


def run(downloader: Downloader, *packs: PackId) -> list[Progress]:
    seen: list[Progress] = []
    downloader.install(packs or ("core",), seen.append, threading.Event())
    return seen


def test_full_download(server: Server, tmp_path: Path) -> None:
    catalog = file_pack(server)
    assert missing(tmp_path, ["core"], catalog=catalog) == ("core",)
    seen = run(Downloader(tmp_path, packs=catalog))
    assert (tmp_path / "core" / "model.bin").read_bytes() == BIG
    assert not list(tmp_path.rglob("*.part"))
    assert is_installed(tmp_path, "core", catalog=catalog)
    assert missing(tmp_path, ["core"], catalog=catalog) == ()
    assert seen[-1].stage == "installed"
    assert seen[-1].done == seen[-1].total == len(BIG)
    assert server.requests[0][2] == "VoiceMate"


def test_is_installed_checks_marker_size_and_version(server: Server, tmp_path: Path) -> None:
    catalog = file_pack(server)
    run(Downloader(tmp_path, packs=catalog))
    assert not is_installed(tmp_path, "core", catalog=file_pack(server, BIG, "0" * 64))
    (tmp_path / "core" / "model.bin").write_bytes(b"short")
    assert not is_installed(tmp_path, "core", catalog=catalog)
    run(Downloader(tmp_path, packs=file_pack(server)))
    (tmp_path / "core" / "installed.json").unlink()
    assert not is_installed(tmp_path, "core", catalog=catalog)


def test_correct_file_is_not_downloaded_again(server: Server, tmp_path: Path) -> None:
    catalog = file_pack(server)
    run(Downloader(tmp_path, packs=catalog))
    (tmp_path / "core" / "installed.json").unlink()
    server.requests.clear()
    run(Downloader(tmp_path, packs=catalog))
    assert server.requests == []
    assert is_installed(tmp_path, "core", catalog=catalog)


@pytest.mark.parametrize("honor_range", [True, False])
def test_resume(server: Server, tmp_path: Path, honor_range: bool) -> None:
    catalog = file_pack(server)
    server.honor_range = honor_range
    (tmp_path / "core").mkdir()
    (tmp_path / "core" / "model.bin.part").write_bytes(BIG[:1000])
    seen = run(Downloader(tmp_path, packs=catalog))
    assert server.requests == [("/model.bin", "bytes=1000-", "VoiceMate")]
    assert (tmp_path / "core" / "model.bin").read_bytes() == BIG
    assert [p.done for p in seen] == sorted(p.done for p in seen)


def test_dropped_connection_and_server_error_are_retried(server: Server, tmp_path: Path) -> None:
    catalog = file_pack(server)
    server.fail_next = 1
    server.truncate_next = 500_000
    run(Downloader(tmp_path, packs=catalog))
    assert [r[1] for r in server.requests] == [None, None, "bytes=500000-"]
    assert (tmp_path / "core" / "model.bin").read_bytes() == BIG


def test_what_arrives_starts_the_count_of_attempts_again(server: Server, tmp_path: Path) -> None:
    server.cuts = [len(BIG) // 8] * 6  # a bad connection, but it goes on: more cuts than attempts
    run(Downloader(tmp_path, packs=file_pack(server)))
    assert len(server.requests) == 7
    assert (tmp_path / "core" / "model.bin").read_bytes() == BIG


def test_a_secure_connection_that_breaks_is_tried_again(
    server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = [ssl.SSLError("bad record"), OSError("the network name is no longer available")]
    transfer = Downloader._transfer

    def _transfer(self: Downloader, *args: Any) -> str:  # noqa: ANN401
        if broken:
            raise broken.pop()
        return transfer(self, *args)

    monkeypatch.setattr(Downloader, "_transfer", _transfer)
    run(Downloader(tmp_path, packs=file_pack(server)))
    assert not broken
    assert (tmp_path / "core" / "model.bin").read_bytes() == BIG


def test_gives_up_after_the_retries(server: Server, tmp_path: Path) -> None:
    server.fail_next = 99
    with pytest.raises(DownloadError) as error:
        run(Downloader(tmp_path, packs=file_pack(server)))
    assert error.value.code == "server"
    assert len(server.requests) == 4


def test_offline(server: Server, tmp_path: Path) -> None:
    def refuse(request: urllib.request.Request, timeout: float) -> downloader_module.Response:
        raise ConnectionRefusedError("no network")

    with pytest.raises(DownloadError) as error:
        run(Downloader(tmp_path, packs=file_pack(server), opener=refuse))
    assert error.value.code == "offline"


def test_wrong_hash(server: Server, tmp_path: Path) -> None:
    catalog = file_pack(server, digest="0" * 64)
    with pytest.raises(DownloadError) as error:
        run(Downloader(tmp_path, packs=catalog))
    assert error.value.code == "corrupted"
    assert len(server.requests) == 2
    assert list((tmp_path / "core").iterdir()) == []


def test_cancel_keeps_the_part_and_resumes(server: Server, tmp_path: Path) -> None:
    catalog = file_pack(server)
    cancel = threading.Event()
    with pytest.raises(DownloadError) as error:
        Downloader(tmp_path, packs=catalog).install(["core"], lambda _: cancel.set(), cancel)
    assert error.value.code == "cancelled"
    kept = (tmp_path / "core" / "model.bin.part").stat().st_size
    assert 0 < kept < len(BIG)
    assert not is_installed(tmp_path, "core", catalog=catalog)
    server.requests.clear()
    run(Downloader(tmp_path, packs=catalog))
    assert server.requests[0][1] == f"bytes={kept}-"
    assert is_installed(tmp_path, "core", catalog=catalog)


def test_not_enough_space(server: Server, tmp_path: Path) -> None:
    with pytest.raises(DownloadError) as error:
        run(Downloader(tmp_path, packs=file_pack(server), free_bytes=lambda _: len(BIG)))
    assert error.value.code == "disk_full"
    assert server.requests == []


def test_disk_full_with_the_last_bytes(server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """What was still in the memory does not fit: only closing the file tells."""
    real = Path.open

    class Full(io.BytesIO):
        def close(self) -> None:
            super().close()
            raise OSError(errno.ENOSPC, "No space left on device")

    def opened(path: Path, mode: str = "r", *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401 - as Path.open
        return Full() if mode in ("ab", "wb") else real(path, mode, *args, **kwargs)

    monkeypatch.setattr(Path, "open", opened)
    with pytest.raises(DownloadError) as error:
        run(Downloader(tmp_path, packs=file_pack(server)))
    assert error.value.code == "disk_full"


def test_disk_full_while_writing(server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*args: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(downloader_module.os, "replace", full)
    with pytest.raises(DownloadError) as error:
        run(Downloader(tmp_path, packs=file_pack(server)))
    assert error.value.code == "disk_full"


def archive_pack(server: Server, wanted: str = "top/model.onnx") -> dict[PackId, ModelPack]:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:bz2") as tar:
        for name, data in (("top/extra.wav", b"no"), ("../evil", b"no"), ("./top/model.onnx", BIG)):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    blob = buffer.getvalue()
    server.files["pack.tar.bz2"] = blob
    archive = PackArchive(
        server.url("pack.tar.bz2"),
        len(blob),
        sha(blob),
        ((wanted, "model.onnx"),),
        (ExtractedFile("model.onnx", len(BIG), sha(BIG)),),
    )
    return {"stt-eu-light": make_pack("stt-eu-light", archive=archive)}


def test_extracts_only_the_listed_members(server: Server, tmp_path: Path) -> None:
    catalog = archive_pack(server)
    root = tmp_path / "store"
    seen = run(Downloader(root, packs=catalog), "stt-eu-light")
    assert sorted(p.name for p in (root / "stt-eu-light").iterdir()) == ["installed.json", "model.onnx"]
    assert [p.name for p in tmp_path.iterdir()] == ["store"]
    assert (root / "stt-eu-light" / "model.onnx").read_bytes() == BIG
    assert "extracting" in {p.stage for p in seen}
    assert is_installed(root, "stt-eu-light", catalog=catalog)


def test_archive_without_the_member(server: Server, tmp_path: Path) -> None:
    with pytest.raises(DownloadError) as error:
        run(Downloader(tmp_path, packs=archive_pack(server, "top/absent")), "stt-eu-light")
    assert error.value.code == "corrupted"
    assert list((tmp_path / "stt-eu-light").iterdir()) == []


def test_progress_is_aggregated_monotonic_and_throttled(server: Server, tmp_path: Path) -> None:
    catalog = {**file_pack(server), **archive_pack(server)}
    ticks = iter(range(10**6))
    seen = run(Downloader(tmp_path, packs=catalog, clock=lambda: next(ticks) * 0.01), "core", "stt-eu-light")
    total = sum(p.download_bytes for p in catalog.values())
    assert {p.total for p in seen} == {total}
    assert [p.done for p in seen] == sorted(p.done for p in seen)
    assert seen[-1].done == total
    # 2 MiB in 64 KiB chunks is 32 reads, 10 ms apart on this clock.
    assert len([p for p in seen if p.stage == "downloading"]) <= 6


def test_remove(server: Server, tmp_path: Path) -> None:
    downloader = Downloader(tmp_path, packs=file_pack(server))
    run(downloader)
    downloader.remove("core")
    downloader.remove("core")
    assert not (tmp_path / "core").exists()


def test_catalog() -> None:
    for pack_id, pack in PACKS.items():
        assert pack.id == pack_id
        assert pack.expected and pack.download_bytes > 0 and pack.memory_mb > 0
        for item in pack.expected:
            assert re.fullmatch(r"[0-9a-f]{64}", item.sha256), item.name
            assert item.size > 0
            assert "/" not in item.name and "\\" not in item.name
        urls = [f.url for f in pack.files]
        if pack.archive:
            assert re.fullmatch(r"[0-9a-f]{64}", pack.archive.sha256)
            assert pack.archive.size > 0
            assert [name for _, name in pack.archive.members] == [f.name for f in pack.archive.extracted]
            urls.append(pack.archive.url)
        for url in urls:
            assert url.startswith("https://") and "/main/" not in url
