"""The engine as a process: what comes in through its pipe."""

from __future__ import annotations

import io
import subprocess
import sys
from pathlib import Path

import pytest

from app.light.__main__ import read_commands
from app.protocol.live import SetMuted, Shutdown, encode

ROOT = Path(__file__).resolve().parents[2]


def test_it_ends_when_the_companion_closes_the_pipe() -> None:
    got: list[object] = []
    lines = [encode(SetMuted(True)).encode(), b"", b"not a message", b'{"t": "from another version"}']
    read_commands(io.BytesIO(b"\n".join(lines)), got.append)

    assert got == [SetMuted(True), Shutdown()]


def test_it_ends_when_the_pipe_breaks() -> None:
    class Broken(io.BytesIO):
        def __next__(self) -> bytes:
            raise OSError("the pipe has been ended")

    got: list[object] = []
    with pytest.raises(OSError, match="ended"):
        read_commands(Broken(), got.append)

    assert got == [Shutdown()]


def test_the_process_ends_well_while_the_pipe_is_still_open() -> None:
    command = [sys.executable, "-m", "app.light"]
    pipe, nowhere = subprocess.PIPE, subprocess.DEVNULL
    with subprocess.Popen(command, cwd=ROOT, stdin=pipe, stdout=nowhere, stderr=pipe) as engine:
        assert engine.stdin is not None and engine.stderr is not None
        try:
            engine.stdin.write(encode(Shutdown()).encode() + b"\n")
            engine.stdin.flush()
            assert engine.wait(60) == 0
        finally:
            engine.kill()
        assert b"Fatal" not in engine.stderr.read()
