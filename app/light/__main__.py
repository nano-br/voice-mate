"""The light engine as a process: `python -m app.light`. JSON lines come in through the standard
input and leave through the standard output; the log goes to the standard error."""

from __future__ import annotations

import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # numpy's library reserves 32 MB for each thread

import logging
import sys
import threading
from collections.abc import Callable
from typing import BinaryIO, NoReturn

from app.light.engine import Engine
from app.light.runtime import full_speed
from app.protocol.live import Message, ProtocolError, Shutdown, decode, encode

log = logging.getLogger(__name__)


def read_commands(source: BinaryIO, post: Callable[[object], None]) -> None:
    """Until the companion closes the pipe, also by dying."""
    try:
        for line in source:
            if not line.strip():
                continue
            try:
                message = decode(line)
            except ProtocolError as error:
                log.warning("ignored a line: %s", error)
                continue
            if message is not None:
                post(message)
    finally:  # whatever happened to the pipe, nobody commands this process any more
        post(Shutdown())


def _own_output() -> BinaryIO:
    """The real standard output, for the protocol only: what a library prints goes to the log."""
    own = os.fdopen(os.dup(1), "wb", buffering=0)
    os.dup2(2, 1)
    return own


def main() -> NoReturn:
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    full_speed()
    output, writing = _own_output(), threading.Lock()

    def send(message: Message) -> None:
        line = encode(message).encode() + b"\n"
        try:
            with writing:
                output.write(line)
        except OSError:  # nobody is reading any more
            engine.post(Shutdown())

    engine = Engine(send)
    threading.Thread(target=read_commands, args=(sys.stdin.buffer, engine.post), name="commands", daemon=True).start()
    engine.run()
    logging.shutdown()
    # Python would close the standard input first, and "commands" is still reading it: that is a crash.
    os._exit(0)


if __name__ == "__main__":
    main()
