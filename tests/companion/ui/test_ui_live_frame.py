"""The window without the native title bar: what it answers to Windows, with Windows faked."""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Callable, Iterator
from typing import Any

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QRect, QRectF  # noqa: E402
from PySide6.QtQml import QQmlEngine  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app.companion.ui.live import frame  # noqa: E402

NCCALCSIZE, NCHITTEST, NCMOUSEMOVE, NCDOWN, NCUP, NCDOUBLE = 0x83, 0x84, 0xA0, 0xA1, 0xA2, 0xA3
MOUSEMOVE, NCMOUSELEAVE = 0x200, 0x2A2
CLIENT, TITLE, MAXIMISE, TOP, TOP_LEFT, TOP_RIGHT = 1, 2, 9, 12, 13, 14
EDGE, WIDTH, HEIGHT = 8, 1000, 700


class FakeWindows:
    is_framed = True
    is_maximised = False
    hides_taskbar = False
    mouse = (0, 0)

    def __init__(self) -> None:
        self.cloaks: list[bool] = []

    def cloak(self, window: int, on: bool) -> None:
        self.cloaks.append(on)

    def default(self, told: Any) -> int:  # noqa: ANN401
        content = frame._Sizes.from_address(told.lParam).rects[0]
        content.left, content.top = content.left + EDGE, content.top + 31
        content.right, content.bottom = content.right - EDGE, content.bottom - EDGE
        return 0

    def framed(self, window: int) -> bool:
        return self.is_framed

    def maximised(self, window: int) -> bool:
        return self.is_maximised

    def edge(self, window: int) -> int:
        return EDGE

    def inside(self, told: Any) -> tuple[int, int, int, int]:  # noqa: ANN401
        return (*self.mouse, WIDTH, HEIGHT)

    def taskbar_hides(self) -> bool:
        return self.hides_taskbar


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> FakeWindows:
    fake = FakeWindows()
    monkeypatch.setattr(frame, "OURS", True)
    monkeypatch.setattr(frame, "_Windows", lambda: fake)
    return fake


@pytest.fixture
def engine(qapp: QApplication) -> Iterator[QQmlEngine]:
    engine = QQmlEngine()
    yield engine
    engine.deleteLater()


@pytest.fixture
def view(windows: FakeWindows, engine: QQmlEngine) -> Iterator[frame.FramedView]:
    view = frame.FramedView(engine)
    view.title_zone = QRectF(0, 0, 800, 48)
    view.maximise_zone = QRectF(900, 0, 46, 32)
    yield view
    view.deleteLater()


def _tell(view: frame.FramedView, message: int, w: int = 0, l: int = 0) -> tuple[bool, int]:  # noqa: E741
    told = frame._Message(hwnd=1, message=message, wParam=w, lParam=l)
    return view.nativeEvent(b"windows_generic_MSG", ctypes.addressof(told))


def _hit(view: frame.FramedView, windows: FakeWindows, x: float, y: float) -> tuple[bool, int]:
    ratio = view.devicePixelRatio()
    windows.mouse = (int(x * ratio), int(y * ratio))
    return _tell(view, NCHITTEST)


@pytest.mark.parametrize(
    ("x", "y", "zone"),
    [
        (400, 300, CLIENT),
        (400, 20, TITLE),
        (920, 16, MAXIMISE),
        (870, 20, CLIENT),
        (400, 3, TOP),
        (3, 3, TOP_LEFT),
        (WIDTH - 3, 3, CLIENT),
        (920, 5, MAXIMISE),
        (870, 5, CLIENT),
        (920, 1, TOP),
        (WIDTH - 1, 1, TOP_RIGHT),
    ],
)
def test_each_place_of_the_content_is_told_apart(
    view: frame.FramedView, windows: FakeWindows, x: int, y: int, zone: int
) -> None:
    assert _hit(view, windows, x, y) == (True, zone)


@pytest.mark.parametrize(("x", "y"), [(-4, 300), (WIDTH + 4, 300), (400, HEIGHT + 4), (400, -4)])
def test_outside_the_content_windows_decides(view: frame.FramedView, windows: FakeWindows, x: int, y: int) -> None:
    assert _hit(view, windows, x, y) == (False, 0)


def test_a_maximised_window_is_not_resized_from_the_top(view: frame.FramedView, windows: FakeWindows) -> None:
    windows.is_maximised = True
    assert _hit(view, windows, 400, 1) == (True, TITLE)


def test_a_window_without_a_title_frame_is_left_to_windows(view: frame.FramedView, windows: FakeWindows) -> None:
    windows.is_framed = False
    assert _hit(view, windows, 400, 20) == (False, 0)
    assert _sizes(view) == ((False, 0), (0, 0, 800, 600))


def _sizes(view: frame.FramedView) -> tuple[tuple[bool, int], tuple[int, int, int, int]]:
    sizes = frame._Sizes()
    content = sizes.rects[0]
    content.left, content.top, content.right, content.bottom = 0, 0, 800, 600
    answer = _tell(view, NCCALCSIZE, 1, ctypes.addressof(sizes))
    return answer, (content.left, content.top, content.right, content.bottom)


@pytest.mark.parametrize(
    ("maximised", "hides", "content"),
    [
        (False, False, (EDGE, 0, 800 - EDGE, 600 - EDGE)),
        (False, True, (EDGE, 0, 800 - EDGE, 600 - EDGE)),
        (True, False, (EDGE, EDGE, 800 - EDGE, 600 - EDGE)),
        (True, True, (EDGE, EDGE, 800 - EDGE, 600 - EDGE - 2)),
    ],
)
def test_the_content_goes_up_to_the_top_edge_and_keeps_the_resizing_edges(
    view: frame.FramedView,
    windows: FakeWindows,
    maximised: bool,
    hides: bool,
    content: tuple[int, int, int, int],
) -> None:
    windows.is_maximised, windows.hides_taskbar = maximised, hides
    assert _sizes(view) == ((True, 0), content)


def test_the_hover_of_the_maximise_button_is_reported_once_per_change(view: frame.FramedView) -> None:
    seen: list[bool] = []
    view.over_maximise.connect(seen.append)
    for message, over in ((NCMOUSEMOVE, MAXIMISE), (NCMOUSEMOVE, MAXIMISE), (NCMOUSEMOVE, TITLE)):
        assert _tell(view, message, over) == (False, 0)
    for leave in (MOUSEMOVE, NCMOUSELEAVE):
        _tell(view, NCMOUSEMOVE, MAXIMISE)
        _tell(view, leave)
    assert seen == [True, False, True, False, True, False]


def test_clicking_our_maximise_button_asks_to_maximise_on_release(view: frame.FramedView) -> None:
    asked: list[None] = []
    view.maximise_asked.connect(lambda: asked.append(None))
    assert _tell(view, NCDOWN, MAXIMISE) == (True, 0)
    assert _tell(view, NCDOUBLE, MAXIMISE) == (True, 0)
    assert not asked
    assert _tell(view, NCUP, MAXIMISE) == (True, 0)
    assert len(asked) == 1
    assert _tell(view, NCDOWN, TITLE) == _tell(view, NCUP, TITLE) == (False, 0)
    assert len(asked) == 1


def test_elsewhere_the_window_answers_nothing(engine: QQmlEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(frame, "OURS", False)
    view = frame.FramedView(engine)
    assert _tell(view, NCHITTEST) == (False, 0)
    view.deleteLater()


def test_it_is_out_of_sight_until_its_first_picture_is_there(
    view: frame.FramedView, windows: FakeWindows, process_events: Callable[..., bool]
) -> None:
    appeared: list[list[bool]] = []
    view.appeared.connect(lambda: appeared.append(windows.cloaks[:]))
    for times in (1, 2):  # also when it comes back
        windows.cloaks.clear()
        view.veil()
        process_events()
        assert (windows.cloaks, len(appeared)) == ([True], times - 1)
        view.frameSwapped.emit()
        view.frameSwapped.emit()
        assert process_events(lambda expected=times: len(appeared) == expected)
        assert appeared[-1] == [True, False]


def test_without_a_picture_it_appears_all_the_same(
    view: frame.FramedView,
    windows: FakeWindows,
    process_events: Callable[..., bool],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(frame, "_EMPTY_MS", 1)
    appeared: list[None] = []
    view.appeared.connect(lambda: appeared.append(None))
    view.veil()
    assert process_events(lambda: windows.cloaks == [True, False])
    view.frameSwapped.emit()  # it was only late
    process_events(lambda: False, 0.1)
    assert (windows.cloaks, len(appeared)) == ([True, False], 1)


def test_hidden_before_it_appeared_it_is_not_left_out_of_sight(
    view: frame.FramedView,
    windows: FakeWindows,
    process_events: Callable[..., bool],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(frame, "_EMPTY_MS", 50)
    appeared: list[None] = []
    view.appeared.connect(lambda: appeared.append(None))
    view.veil()
    view.show()
    view.hide()
    process_events(lambda: False, 0.1)
    assert (windows.cloaks, appeared) == ([True, False], [])


def test_placing_and_closing_it_keeps_the_area_and_tells_the_owner(view: frame.FramedView) -> None:
    closed: list[None] = []
    view.closed.connect(lambda: closed.append(None))
    view.place(QRect(40, 60, 640, 480))
    assert view.geometry() == QRect(40, 60, 640, 480)
    assert not view.isVisible()
    view.close()
    assert closed


@pytest.mark.skipif(sys.platform != "win32", reason="user32 only exists on Windows")
def test_the_mouse_on_a_screen_left_of_the_main_one_has_negative_coordinates() -> None:
    class User32:
        def ScreenToClient(self, window: int, point: Any) -> int:  # noqa: ANN401, N802
            point._obj.x += 1000
            point._obj.y += 100
            return 1

        def GetClientRect(self, window: int, rect: Any) -> int:  # noqa: ANN401, N802
            rect._obj.right, rect._obj.bottom = WIDTH, HEIGHT
            return 1

    windows = frame._Windows()
    windows._user32 = User32()  # type: ignore[assignment]
    packed = ((-20 & 0xFFFF) << 16) | (-500 & 0xFFFF)
    assert windows.inside(frame._Message(hwnd=1, lParam=packed)) == (500, 80, WIDTH, HEIGHT)
