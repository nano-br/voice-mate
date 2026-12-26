"""How many pictures the live conversation gets, and how plain they are, on the computer that draws them."""

from __future__ import annotations

import time
from collections.abc import Callable
from math import ceil
from typing import Final

from PySide6.QtCore import Property, QEvent, QObject, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QRhi
from PySide6.QtQuick import QQuickView, QQuickWindow
from shiboken6 import isValid

from app.companion.ui.live.fox.item import has_card

_PLAINEST: Final = 2
_LOOKED_AT: Final = 90  # pictures, before the computer is judged by them
_TOO_MANY: Final = 60  # of them late
_LATE: Final = 1.35  # times what a picture should take
_REST_S: Final = 60.0  # until the better pictures are tried again, and twice as long after each time they fail
_LONGEST_REST_S: Final = 3_600.0
_HELD_S: Final = 0.12  # a picture waits so long for a step of the clock


class Pace(QObject):
    """`ease` is how much the computer is spared: 1 half of the pictures, 2 also smaller and plainer ones, as when
    there is no graphics card and the processor draws them.

    One that cannot keep up is spared more. It may only have been busy, so the better pictures are tried again.
    """

    changed = Signal()

    def __init__(self, parent: QObject | None = None, now: Callable[[], float] = time.monotonic) -> None:
        super().__init__(parent)
        self._now = now
        self._weak = False
        self._eased = 0
        self._pictures = self._late = 0
        self._bettered = -_LONGEST_REST_S  # when the better pictures were tried
        self._rest = _REST_S
        self._again = 0.0  # when they are next
        self._stepped = False  # there is something new to show
        self._drawn = 0.0
        self._held: QQuickView | None = None
        self._later = QTimer(self, singleShot=True, timerType=Qt.TimerType.PreciseTimer)
        self._later.timeout.connect(self._ask_again)

    @property
    def _ease(self) -> int:
        return _PLAINEST if self._weak else self._eased

    ease = Property(int, lambda self: self._ease, notify=changed)

    def drawn_with(self, rhi: QRhi | None) -> None:
        """What draws the windows is known."""
        weak = rhi is not None and not has_card(rhi)
        if weak != self._weak:
            self._weak = weak
            self.changed.emit()

    @Slot(QObject, result=float)
    def due(self, window: QQuickWindow | None) -> float:
        """The seconds a picture should take where the window is: sixty in each of them are enough, and there are
        screens that show fewer."""
        shown = window.screen().refreshRate() if window is not None else 0.0
        return 1 / (shown if 0.0 < shown < 60.0 else 60.0)

    @Slot(float, float)
    def step(self, took: float, due: float) -> None:
        """The clock moves on: the seconds since its last step, and how many they should have been."""
        self._stepped = True
        self._pictures += 1
        self._late += took > due * _LATE
        if self._pictures < _LOOKED_AT:
            return
        late, now = self._late > _TOO_MANY, self._now()
        self.forget()
        if late and self._eased < _PLAINEST:
            self._rest = min(2 * self._rest, _LONGEST_REST_S) if now - self._bettered < _REST_S else _REST_S
            self._again = now + self._rest
            self._ease_to(self._eased + 1)
        elif not late and self._eased and now >= self._again:
            self._bettered = now
            self._again = now + _REST_S
            self._ease_to(self._eased - 1)

    @Slot()
    def forget(self) -> None:
        """The last pictures say nothing about the computer: the window was hidden, or is being resized."""
        self._pictures = self._late = 0

    def _ease_to(self, ease: int) -> None:
        self._eased = ease
        self.changed.emit()

    # --- one picture for each step --------------------------------------------------------------------

    def tame(self, view: QQuickView) -> None:
        """Qt asks for each picture a second time when the fox or a layer is in it, and an animation of the interface
        for as many as the screen can show. Where they are dear, only a step of the clock is worth one."""
        view.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt)
        if event.type() != QEvent.Type.UpdateRequest or not self._ease or not isinstance(watched, QQuickView):
            return False
        now = self._now()
        early = self._drawn + _HELD_S - now
        if early > 0 and not self._stepped:
            self._held = watched
            self._later.start(ceil(early * 1000))
            return True
        self._later.stop()
        self._stepped = False
        self._drawn = now
        return False

    def _ask_again(self) -> None:
        view, self._held = self._held, None
        if view is not None and isValid(view):
            view.requestUpdate()
