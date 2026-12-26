"""A window whose content goes up to the top edge, with the buttons of the title drawn by us.

Windows still owns the frame: the shadow, the round corners, resizing, snapping (its menu opens over
the maximise button) and the menu of the title. Qt has a way of its own for this, but it paints the
icon, the title and coarse buttons over the content.
"""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Callable
from typing import Final

from PySide6.QtCore import QByteArray, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QHideEvent
from PySide6.QtQml import QQmlEngine
from PySide6.QtQuick import QQuickView

OURS: Final = sys.platform == "win32"  # elsewhere the window keeps its usual title

_CAPTION: Final = 0x00C00000  # WS_CAPTION: gone in full screen
_CLIENT, _TITLE, _MAXIMISE = 1, 2, 9
_TOP, _TOP_LEFT, _TOP_RIGHT = 12, 13, 14
_THIN: Final = 2
_CLOAK: Final = 13  # DWMWA_CLOAK
_EMPTY_MS: Final = 1_500  # it appears then, also without a picture
_FRESH_MS: Final = 40  # from the first picture until the graphics card has finished it


class FramedView(QQuickView):
    """Closing it hides it: whoever owns it decides what else ends."""

    closed = Signal()
    appeared = Signal()  # with its first picture, since it was hidden
    maximise_asked = Signal()
    over_maximise = Signal(bool)  # the mouse: Windows does not tell it to the content

    def __init__(self, engine: QQmlEngine) -> None:
        super().__init__(engine, None)  # type: ignore[call-overload]  # None is a window
        self.title_zone = QRectF()  # drags the window
        self.maximise_zone = QRectF()
        self._over = False
        self._veiled = False
        self._unveiling = QTimer(self, singleShot=True)
        self._unveiling.timeout.connect(self._unveil)
        self._answers: dict[int, Callable[[_Message], int | None]] = {}
        if OURS:
            self._windows = _Windows()
            self._answers = {
                0x0083: self._fill,  # WM_NCCALCSIZE
                0x0084: self._hit,  # WM_NCHITTEST
                0x00A0: self._move,  # WM_NCMOUSEMOVE
                0x00A1: self._press,  # WM_NCLBUTTONDOWN
                0x00A2: self._release,  # WM_NCLBUTTONUP
                0x00A3: self._press,  # WM_NCLBUTTONDBLCLK
                0x0200: self._leave,  # WM_MOUSEMOVE
                0x02A2: self._leave,  # WM_NCMOUSELEAVE
            }

    def place(self, area: QRect) -> None:
        self.create()  # first: Qt sizes a window that does not exist yet with the title it would have
        self.setGeometry(area)

    def veil(self) -> None:
        """Before it is shown. The first picture takes a moment, and until then Windows would show an empty
        rectangle: it appears when both are ready."""
        self._cover(True)
        self.frameSwapped.connect(self._pictured, Qt.ConnectionType.SingleShotConnection)
        self._unveiling.start(_EMPTY_MS)

    def _pictured(self) -> None:
        if self._veiled:
            self._unveiling.start(_FRESH_MS)

    def _unveil(self) -> None:
        self._cover(False)
        self.appeared.emit()

    def _cover(self, veiled: bool) -> None:
        if OURS and veiled != self._veiled:
            self._windows.cloak(int(self.winId()), veiled)
        self._veiled = veiled

    def hideEvent(self, event: QHideEvent) -> None:  # noqa: N802 (Qt)
        self._unveiling.stop()
        self._cover(False)
        super().hideEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt)
        self.closed.emit()
        super().closeEvent(event)

    def nativeEvent(  # noqa: N802 (Qt)
        self, kind: QByteArray | bytes | bytearray | memoryview, message: int
    ) -> tuple[bool, int]:
        if self._answers:
            told = _Message.from_address(int(message))
            answer = self._answers.get(told.message)
            result = answer(told) if answer is not None else None
            if result is not None:
                return True, result
        return False, 0

    # --- what Windows asks ------------------------------------------------------------------------

    def _fill(self, told: _Message) -> int | None:
        """How much of the window is content: all but the edges that resize it."""
        windows = self._windows
        if not told.wParam or not windows.framed(told.hwnd):
            return None
        content = _Sizes.from_address(told.lParam).rects[0]
        top = content.top
        windows.default(told)
        content.top = top
        if windows.maximised(told.hwnd):  # Windows hangs these edges out of the screen
            content.top += windows.edge(told.hwnd)
            if windows.taskbar_hides():
                content.bottom -= _THIN  # or the taskbar would never come back
        return 0

    def _hit(self, told: _Message) -> int | None:
        windows = self._windows
        if not windows.framed(told.hwnd):
            return None
        x, y, width, height = windows.inside(told)
        if not (0 <= x < width and 0 <= y < height):
            return None  # an edge: Windows knows it
        point = QPointF(x, y) / self.devicePixelRatio()
        buttons = (
            not self.maximise_zone.isEmpty() and point.x() >= 2 * self.maximise_zone.left() - self.maximise_zone.right()
        )
        edge = _THIN if buttons else windows.edge(told.hwnd)
        if y < edge and not windows.maximised(told.hwnd):
            return _TOP_LEFT if x < edge * 2 else _TOP_RIGHT if x >= width - edge * 2 else _TOP
        if self.maximise_zone.contains(point):
            return _MAXIMISE
        return _TITLE if self.title_zone.contains(point) else _CLIENT

    def _move(self, told: _Message) -> None:
        self._set_over(told.wParam == _MAXIMISE)

    def _leave(self, _told: _Message) -> None:
        self._set_over(False)

    def _set_over(self, over: bool) -> None:
        if over != self._over:
            self._over = over
            self.over_maximise.emit(over)

    def _press(self, told: _Message) -> int | None:
        return 0 if told.wParam == _MAXIMISE else None  # Windows would draw a button of its own

    def _release(self, told: _Message) -> int | None:
        if told.wParam != _MAXIMISE:
            return None
        self.maximise_asked.emit()
        return 0


class _Rect(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _Message(ctypes.Structure):
    """MSG"""

    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("message", ctypes.c_uint),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t),
        ("time", ctypes.c_ulong),
        ("pt", _Point),
    ]


class _Sizes(ctypes.Structure):
    """NCCALCSIZE_PARAMS"""

    _fields_ = [("rects", _Rect * 3), ("position", ctypes.c_void_p)]


class _TaskbarData(ctypes.Structure):
    """APPBARDATA"""

    _fields_ = [
        ("size", ctypes.c_ulong),
        ("hwnd", ctypes.c_void_p),
        ("message", ctypes.c_uint),
        ("edge", ctypes.c_uint),
        ("rect", _Rect),
        ("lParam", ctypes.c_ssize_t),
    ]


class _Windows:
    """The few calls to Windows, with their types: our own handle, so nobody else's are changed."""

    def __init__(self) -> None:
        self._user32: ctypes.CDLL
        self._shell32: ctypes.CDLL
        self._dwm: ctypes.CDLL
        if sys.platform != "win32":
            raise OSError("these windows only exist on Windows")
        user32 = ctypes.WinDLL("user32")
        self._shell32 = ctypes.WinDLL("shell32")
        self._dwm = ctypes.WinDLL("dwmapi")
        handle, number, size = ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t
        for name, arguments, result in (
            ("DefWindowProcW", [handle, ctypes.c_uint, ctypes.c_size_t, size], size),
            ("GetWindowLongW", [handle, number], ctypes.c_long),
            ("IsZoomed", [handle], number),
            ("ScreenToClient", [handle, ctypes.POINTER(_Point)], number),
            ("GetClientRect", [handle, ctypes.POINTER(_Rect)], number),
            ("GetDpiForWindow", [handle], ctypes.c_uint),
            ("GetSystemMetricsForDpi", [number, ctypes.c_uint], number),
        ):
            function = getattr(user32, name)
            function.argtypes, function.restype = arguments, result
        self._user32 = user32

    def default(self, told: _Message) -> int:
        return int(self._user32.DefWindowProcW(told.hwnd, told.message, told.wParam, told.lParam))

    def framed(self, window: int) -> bool:
        return int(self._user32.GetWindowLongW(window, -16)) & _CAPTION == _CAPTION

    def cloak(self, window: int, on: bool) -> None:
        """It is there for everyone, and only the screen does not show it."""
        value = ctypes.c_int(on)
        self._dwm.DwmSetWindowAttribute(ctypes.c_void_p(window), _CLOAK, ctypes.byref(value), ctypes.sizeof(value))

    def maximised(self, window: int) -> bool:
        return bool(self._user32.IsZoomed(window))

    def edge(self, window: int) -> int:
        """Of the part that resizes: SM_CYSIZEFRAME + SM_CXPADDEDBORDER."""
        dpi = self._user32.GetDpiForWindow(window)
        return int(self._user32.GetSystemMetricsForDpi(33, dpi) + self._user32.GetSystemMetricsForDpi(92, dpi))

    def inside(self, told: _Message) -> tuple[int, int, int, int]:
        """Where the mouse is in the content, and the size of the content."""
        point = _Point(ctypes.c_short(told.lParam & 0xFFFF).value, ctypes.c_short(told.lParam >> 16 & 0xFFFF).value)
        rect = _Rect()
        self._user32.ScreenToClient(told.hwnd, ctypes.byref(point))
        self._user32.GetClientRect(told.hwnd, ctypes.byref(rect))
        return point.x, point.y, rect.right, rect.bottom

    def taskbar_hides(self) -> bool:
        data = _TaskbarData(size=ctypes.sizeof(_TaskbarData))
        return bool(self._shell32.SHAppBarMessage(4, ctypes.byref(data)) & 1)  # ABM_GETSTATE, ABS_AUTOHIDE
