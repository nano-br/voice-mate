"""Which sound devices Windows is using now.

PortAudio reads the list of devices once. People plug in headphones in the middle of a
conversation, so the engine asks Windows for the default devices every couple of seconds and opens
its streams again when they change. Plain COM through ctypes: no extra dependency.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import uuid
from collections.abc import Callable
from typing import Final, Literal

log = logging.getLogger(__name__)

Flow = Literal["output", "input"]
MicrophoneAccess = Literal["allowed", "denied"]

_FLOWS: Final[dict[Flow, int]] = {"output": 0, "input": 1}  # EDataFlow
_MULTIMEDIA: Final = 1  # ERole: what "default device" means in the sound settings
_CLSCTX_ALL: Final = 23
_ENUMERATOR: Final = "BCDE0395-E52F-467C-8E3D-C4579291692E"  # MMDeviceEnumerator
_IENUMERATOR: Final = "A95664D2-9614-4F35-A746-DE8DB63617E6"
# Places in the virtual tables.
_RELEASE, _GET_DEFAULT, _GET_ID = 2, 4, 5
_CONSENT: Final = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"


def _guid(text: str) -> ctypes.Array[ctypes.c_char]:
    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)


def _method(pointer: ctypes.c_void_p, index: int, *types: type) -> Callable[..., int]:
    if sys.platform != "win32":
        raise OSError("COM only exists on Windows")
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)
    method: Callable[..., int] = prototype(table[index] or 0)
    return method


class DefaultDevices:
    """`current()` gives an identifier of the default device of each kind, None without one."""

    def __init__(self) -> None:
        self._enumerator = ctypes.c_void_p()
        self._free: Callable[[ctypes.c_void_p], object]
        if sys.platform != "win32":
            return
        ole = ctypes.OleDLL("ole32")
        ole.CoInitializeEx.restype = ctypes.c_long
        try:
            ole.CoInitializeEx(None, 0)
        except OSError:  # already started in the other mode: just as good here
            log.debug("COM was already initialized in this thread")
        ole.CoCreateInstance(_guid(_ENUMERATOR), None, _CLSCTX_ALL, _guid(_IENUMERATOR), ctypes.byref(self._enumerator))
        free = ole.CoTaskMemFree
        free.argtypes, free.restype = [ctypes.c_void_p], None
        self._free = free

    def current(self) -> tuple[str | None, str | None]:
        return self._default("output"), self._default("input")

    def _default(self, flow: Flow) -> str | None:
        if not self._enumerator:
            return None
        device = ctypes.c_void_p()
        get_default = _method(self._enumerator, _GET_DEFAULT, ctypes.c_int, ctypes.c_int, ctypes.c_void_p)
        if get_default(self._enumerator, _FLOWS[flow], _MULTIMEDIA, ctypes.byref(device)) < 0 or not device:
            return None
        text = ctypes.c_void_p()
        try:
            if _method(device, _GET_ID, ctypes.c_void_p)(device, ctypes.byref(text)) < 0:
                return None
            return ctypes.wstring_at(text)
        finally:
            if text:
                self._free(text)
            _method(device, _RELEASE)(device)


def microphone_access() -> MicrophoneAccess:
    """Whether Windows' privacy settings let desktop programs hear the microphone."""
    if sys.platform != "win32":
        return "allowed"
    import winreg

    for path in (_CONSENT, _CONSENT + r"\NonPackaged"):
        for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(root, path) as key:
                    if winreg.QueryValueEx(key, "Value")[0] == "Deny":
                        return "denied"
            except OSError:
                continue
    return "allowed"
