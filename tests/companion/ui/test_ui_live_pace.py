"""How much the live conversation asks of the computer that draws it."""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace
from typing import cast

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QByteArray, QEvent, QObject  # noqa: E402
from PySide6.QtGui import QRhi, QRhiDriverInfo  # noqa: E402
from PySide6.QtQuick import QQuickView, QQuickWindow  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from shiboken6 import delete  # noqa: E402

from app.companion.ui.live.pace import Pace  # noqa: E402

DUE = 1 / 60
LOOKED_AT = 90  # pictures


class Watched:
    """A pace over a clock that only moves by hand."""

    def __init__(self) -> None:
        self.now = 1_000.0
        self.pace = Pace(now=lambda: self.now)
        self.told: list[int] = []
        self.pace.changed.connect(lambda: self.told.append(self.ease))

    @property
    def ease(self) -> int:
        return cast(int, self.pace.ease)

    def draw(self, pictures: int, late: float = 0.0) -> None:
        """So many pictures, and what part of them is late."""
        for number in range(pictures):
            took = DUE * (2.0 if number % 100 < late * 100 else 1.0)
            self.now += took
            self.pace.step(took, DUE)


@pytest.fixture
def watched(qapp: QApplication) -> Watched:
    return Watched()


def test_a_computer_that_keeps_up_gets_all_the_pictures(watched: Watched) -> None:
    watched.draw(60 * 60, late=0.4)
    assert watched.ease == 0 and watched.told == []


def test_one_that_cannot_gets_half_of_them_and_then_plainer_ones(watched: Watched) -> None:
    watched.draw(LOOKED_AT - 1, late=1.0)
    assert watched.ease == 0
    watched.draw(1, late=1.0)
    assert watched.ease == 1
    watched.draw(5 * LOOKED_AT, late=1.0)
    assert watched.ease == 2 and watched.told == [1, 2]


def test_a_computer_that_was_only_busy_gets_them_all_back(watched: Watched) -> None:
    watched.draw(2 * LOOKED_AT, late=1.0)
    assert watched.ease == 2
    watched.draw(60 * 50)
    assert watched.ease == 2
    watched.draw(60 * 15)
    assert watched.ease == 1
    watched.draw(60 * 65)
    assert watched.ease == 0


def test_better_pictures_that_do_not_last_are_tried_ever_less_often(watched: Watched) -> None:
    waited: list[float] = []
    watched.draw(LOOKED_AT, late=1.0)
    for _ in range(4):
        since = watched.now
        while watched.ease:
            watched.draw(LOOKED_AT)
        waited.append(watched.now - since)
        watched.draw(LOOKED_AT, late=1.0)
        assert watched.ease == 1
    assert [round(waited[at + 1] / waited[at], 1) for at in range(3)] == [2.0, 2.0, 2.0]
    assert waited[0] == pytest.approx(60, abs=3)

    for _ in range(12):
        watched.now += 4_000
        watched.draw(LOOKED_AT)
        assert watched.ease == 0  # after an hour it is always worth another try
        watched.draw(LOOKED_AT, late=1.0)


def test_the_pictures_of_a_window_that_is_resized_are_not_counted(watched: Watched) -> None:
    for _ in range(5):
        watched.draw(LOOKED_AT - 1, late=1.0)
        watched.pace.forget()
    assert watched.ease == 0


@pytest.mark.parametrize(("shows", "due"), [(144.0, 60), (60.0, 60), (59.94, 59.94), (30.0, 30), (0.0, 60)])
def test_a_screen_that_shows_few_pictures_is_no_slow_computer(watched: Watched, shows: float, due: float) -> None:
    window = cast(QQuickWindow, SimpleNamespace(screen=lambda: SimpleNamespace(refreshRate=lambda: shows)))
    assert watched.pace.due(window) == pytest.approx(1 / due)
    assert watched.pace.due(None) == pytest.approx(1 / 60)  # it is about to go


def _drawn_by(kind: QRhiDriverInfo.DeviceType, name: bytes = b"") -> QRhi:
    return cast(QRhi, SimpleNamespace(driverInfo=lambda: SimpleNamespace(deviceType=kind, deviceName=QByteArray(name))))


def test_without_a_graphics_card_they_are_plain_from_the_start(watched: Watched) -> None:
    kinds = QRhiDriverInfo.DeviceType
    for card in (kinds.UnknownDevice, kinds.IntegratedDevice, kinds.DiscreteDevice):
        watched.pace.drawn_with(_drawn_by(card))
    watched.pace.drawn_with(None)  # nothing is known
    assert watched.ease == 0 and watched.told == []
    watched.pace.drawn_with(_drawn_by(kinds.CpuDevice))
    assert watched.ease == 2 and watched.told == [2]
    watched.draw(60 * 200)
    assert watched.ease == 2


@pytest.mark.parametrize(
    ("name", "ease"),
    [
        (b"Mesa llvmpipe (LLVM 17.0.6, 256 bits) 4.5 (Compatibility Profile) Mesa 24.0.9", 2),
        (b"Google SwiftShader OpenGL ES 3.0 SwiftShader 4.1.0.7", 2),
        (b"Intel Mesa Intel(R) UHD Graphics 620 (KBL GT2) 4.6 (Compatibility Profile) Mesa 24.0.9", 0),
        (b"AMD Radeon RX 9070 XT", 0),
    ],
)
def test_opengl_only_tells_by_a_name_that_the_processor_draws(watched: Watched, name: bytes, ease: int) -> None:
    watched.pace.drawn_with(_drawn_by(QRhiDriverInfo.DeviceType.UnknownDevice, name))
    assert watched.ease == ease


class Asked(QQuickView):
    """A window that only counts how often it is asked for a picture."""

    def __init__(self) -> None:
        super().__init__()
        self.times = 0

    def requestUpdate(self) -> None:  # noqa: N802 (Qt)
        self.times += 1


def test_where_pictures_are_dear_each_step_gets_one(watched: Watched, process_events: Callable[..., bool]) -> None:
    pace, view = watched.pace, Asked()

    def drawn(ask: QEvent.Type = QEvent.Type.UpdateRequest, of: QObject = view) -> bool:
        return not pace.eventFilter(of, QEvent(ask))

    assert all(drawn() for _ in range(5))  # where they are not, all that are asked for
    pace._ease_to(1)
    pace.step(DUE, DUE)
    assert drawn()
    assert not drawn() and not drawn()  # the same picture again
    assert drawn(QEvent.Type.Expose) and drawn(of=QObject())
    watched.now += 0.033
    pace.step(0.033, 0.033)
    assert drawn() and not drawn()

    assert view.times == 0
    assert process_events(lambda: view.times == 1, 2.0)  # what was held is asked for again
    watched.now += 0.13  # and shown, also when the clock stands still
    assert drawn()
    view.deleteLater()


def test_a_window_that_is_gone_is_not_asked(watched: Watched, process_events: Callable[..., bool]) -> None:
    pace, view = watched.pace, Asked()
    pace._ease_to(2)
    assert not pace.eventFilter(view, QEvent(QEvent.Type.UpdateRequest))
    assert pace.eventFilter(view, QEvent(QEvent.Type.UpdateRequest))
    delete(view)
    pace._ask_again()
    assert not process_events(lambda: view.times > 0, 0.2)
