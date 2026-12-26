"""ONNX Runtime sessions, processor threads and Windows' power throttling."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    import onnxruntime

log = logging.getLogger(__name__)

_PROCESS_POWER_THROTTLING: Final = 4  # PROCESS_INFORMATION_CLASS
_EXECUTION_SPEED: Final = 0x1
_IGNORE_TIMER_RESOLUTION: Final = 0x4


def session(
    model: Path | bytes, threads: int = 1, *, unpacked: bool = False, frugal: bool = False
) -> onnxruntime.InferenceSession:
    """A processor only session. The small models are faster on one thread than on many.

    `unpacked`: the weights that are kept in 8 bits are turned into floats once, and not at every run. It takes four
    times their memory, and is worth it where that is most of the work.
    `frugal`: the memory it works in is given back after every run, which then takes a tenth longer. It is for a model
    that needs a lot of it, now and then."""
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    options.log_severity_level = 3
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    if unpacked:
        options.add_session_config_entry("session.disable_quant_qdq", "1")
    options.enable_cpu_mem_arena = not frugal
    source = str(model) if isinstance(model, Path) else model
    opened = onnxruntime.InferenceSession(source, options, providers=["CPUExecutionProvider"])
    if isinstance(model, bytes):
        opened._model_bytes = None  # it would keep them for as long as it lives, to open them on another processor
    return opened


def worker_threads(requested: int = 0, cores: int | None = None) -> int:
    """Threads for recognition and for the voice: enough to be live, never the whole machine."""
    if requested > 0:
        return requested
    available = cores or os.cpu_count() or 4
    if available >= 12:
        return 4
    return 3 if available >= 8 else 2


def full_speed() -> bool:
    """Ask Windows not to throttle this process. Without a window it counts as a background
    program (EcoQoS): the voice then takes two to three times longer. True when it applied."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    class PowerThrottling(ctypes.Structure):
        _fields_ = [
            ("Version", wintypes.ULONG),
            ("ControlMask", wintypes.ULONG),
            ("StateMask", wintypes.ULONG),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.SetProcessInformation.restype = wintypes.BOOL
    state = PowerThrottling(1, _EXECUTION_SPEED | _IGNORE_TIMER_RESOLUTION, 0)
    applied = kernel.SetProcessInformation(
        kernel.GetCurrentProcess(), _PROCESS_POWER_THROTTLING, ctypes.byref(state), ctypes.sizeof(state)
    )
    if not applied:
        log.info("Windows kept its power throttling (error %s)", ctypes.get_last_error())
    return bool(applied)
