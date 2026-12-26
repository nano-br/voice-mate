"""Whether the person wants things to move on the screen."""

from __future__ import annotations

import ctypes
import sys


def animations_wanted() -> bool:
    """Windows > Accessibility > Visual effects > Animation effects."""
    if sys.platform != "win32":
        return True
    wanted = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(wanted), 0)  # SPI_GETCLIENTAREAANIMATION
    return bool(wanted.value)
