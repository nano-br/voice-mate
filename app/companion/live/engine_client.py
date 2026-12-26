"""The light engine as a child process: commands go to its standard input, events come from its output.

The engine ends by itself when this process does, because the pipe closes. Everything here runs on
the conversation's thread (`post`); a reader thread only brings the lines to it.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Final, Protocol

from app.companion.runtime import Task
from app.protocol.live import Configure, Message, ProtocolError, Shutdown, Stage, decode, encode

log = logging.getLogger(__name__)

RESTARTS_S: Final = (0.2, 2.0, 6.0)  # how long to wait after each death in a row
_WELL_S: Final = 60.0  # alive for this long, the deaths before do not count
_END_S: Final = 3.0
_LOG_BYTES: Final = 1_000_000


class EngineProcess(Protocol):
    def write(self, line: bytes) -> None:
        """Raises OSError when it is gone."""

    def read_line(self) -> bytes:
        """Blocks; empty at the end."""

    def end(self, timeout: float) -> None:
        """Closes its input and waits; then it is killed."""


class PopenEngine:
    def __init__(self, command: Sequence[str], log_file: Path) -> None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        if log_file.exists() and log_file.stat().st_size > _LOG_BYTES:
            log_file.replace(log_file.with_suffix(".old.log"))
        with log_file.open("ab") as errors:
            self._process = subprocess.Popen(
                list(command),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=errors,
                cwd=None if getattr(sys, "frozen", False) else Path(__file__).parents[3],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # only on Windows
            )
        assert self._process.stdin is not None and self._process.stdout is not None
        self._input, self._output = self._process.stdin, self._process.stdout

    def write(self, line: bytes) -> None:
        self._input.write(line)
        self._input.flush()

    def read_line(self) -> bytes:
        return self._output.readline()

    def end(self, timeout: float) -> None:
        try:
            self._input.close()
        except OSError:
            pass
        try:
            self._process.wait(timeout)
        except subprocess.TimeoutExpired:
            log.warning("the light engine did not end by itself")
            self._process.kill()


class EngineClient:
    def __init__(
        self,
        command: Callable[[], Sequence[str]],
        config: Callable[[], Configure],
        emit: Callable[[Message], None],
        post: Callable[[Task], None],
        later: Callable[[float, Task], object],
        clock: Callable[[], float],
        log_file: Path,
        *,
        spawn: Callable[[Sequence[str], Path], EngineProcess] = PopenEngine,
    ) -> None:
        self._command = command
        self._config = config
        self._emit = emit
        self._post = post
        self._later = later
        self._clock = clock
        self._log_file = log_file
        self._spawn = spawn
        self._process: EngineProcess | None = None
        self._number = 0  # of the process, to ignore the last lines of the one before
        self._began = 0.0
        self._deaths = 0
        self._wanted = False

    @property
    def running(self) -> bool:
        return self._process is not None

    def start(self) -> None:
        self._wanted = True
        if self._process is None:
            self._deaths = 0
            self._launch()

    def stop(self) -> None:
        self._wanted = False
        process, self._process = self._process, None
        self._number += 1
        if process is not None:
            self._write(process, Shutdown())
            threading.Thread(target=process.end, args=(_END_S,), name="live-engine-end", daemon=True).start()

    def configure(self) -> None:
        """A setting changed: the engine reloads what is different."""
        self.send(self._config())

    def send(self, message: Message) -> None:
        if self._process is not None:
            self._write(self._process, message)

    # --- the process ---------------------------------------------------------------------------

    def _launch(self) -> None:
        if not self._wanted or self._process is not None:
            return
        self._number += 1
        self._began = self._clock()
        try:
            process = self._spawn(self._command(), self._log_file)
        except OSError as error:
            self._died(f"cannot start: {error}")
            return
        self._process = process
        threading.Thread(target=self._read, args=(process, self._number), name="live-engine", daemon=True).start()
        self.configure()

    def _write(self, process: EngineProcess, message: Message) -> None:
        try:
            process.write(encode(message).encode() + b"\n")
        except (OSError, ValueError) as error:  # its end comes through the reader
            log.warning("the light engine does not listen: %s", error)

    def _read(self, process: EngineProcess, number: int) -> None:
        while line := process.read_line():
            try:
                message = decode(line)
            except ProtocolError as error:
                log.warning("ignored a line of the light engine: %s", error)
                continue
            if message is not None:
                self._post(lambda message=message: self._came(number, message))  # type: ignore[misc]
        self._post(lambda: self._ended(number))

    def _came(self, number: int, message: Message) -> None:
        if number == self._number:
            self._emit(message)

    def _ended(self, number: int) -> None:
        if number != self._number:
            return
        process, self._process = self._process, None
        if process is not None:
            process.end(0)
        self._died("it ended by itself")

    def _died(self, why: str) -> None:
        if self._clock() - self._began > _WELL_S:
            self._deaths = 0
        log.error("the light engine is not running: %s (see %s)", why, self._log_file)
        self._emit(Stage("failed", why))
        if self._deaths < len(RESTARTS_S):
            self._later(RESTARTS_S[self._deaths], self._launch)
        self._deaths += 1
