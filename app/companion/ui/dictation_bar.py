"""What is being dictated, at the bottom of the screen, while another window keeps the keyboard.

`next_view` decides what there is to tell, `DictationStrip` paints it and lets every click
through, and `DictationBar` brings both together inside the app.
"""

from __future__ import annotations

import math
import random
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Final, Literal

from PySide6.QtCore import QElapsedTimer, QObject, QPointF, QRectF, Qt, QTimer, Signal, Slot
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QHideEvent,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QWidget

from app.companion.contract import CompanionSnapshot, DictationBarLook
from app.companion.live.contract import DictationView, LiveService, LiveSnapshot, LiveSound
from app.companion.ui.motion import animations_wanted
from app.i18n import _
from app.protocol.live import Level

BarKind = Literal["off", "opening", "listening", "writing", "copied", "not_copied", "nothing"]
Face = Literal["awake", "half", "shut", "reading", "happy", "sorry"]
Peek = Literal[Face, "paws"]  # app/companion/assets/fox/peek-*.webp, all in the same frame
_SAME_POSE: Final[frozenset[Face]] = frozenset({"awake", "half", "shut", "happy"})  # only the face changes

_OVER: Final[frozenset[BarKind]] = frozenset({"off", "copied", "not_copied", "nothing"})

_PICTURES: Final = Path(__file__).resolve().parents[1] / "assets" / "fox"

# Pixels of a screen at 100%.
WIDEST: Final = 640.0
HEIGHT: Final = 52.0
_ABOVE_TASKBAR: Final = 26.0
_HEADROOM: Final = 90.0  # for the fox, over the strip
_AROUND: Final = 40.0  # for the shadow
_WAVE: Final = 31.0
_FOX: Final = 90.0  # its pictures are this wide
_CHIN: Final = 8.0  # of the head stays behind the strip
_CLAWS: Final = 16.0  # of the paws hangs in front of it

_STAYS_S: Final[dict[BarKind, float]] = {"copied": 1.9, "nothing": 2.4, "not_copied": 3.8}
_FRAME_MS: Final = 16
_FRESH_S: Final = 0.18  # a word takes this long to appear

_PILL: Final = QColor("#17122a")
_LINE: Final = QColor(255, 255, 255, 34)
_INK: Final = QColor("#f6f2fb")
_FAINT: Final = QColor("#a79ebd")
_CORAL: Final = QColor("#ff8a80")
_VIOLET: Final = QColor("#a78bfa")
_MINT: Final = QColor("#7fe0b4")


@dataclass(frozen=True)
class BarView:
    kind: BarKind = "off"
    text: str = ""  # the words so far
    stable: int = 0  # characters of `text` that will not change
    since: float | None = None  # time.time() when the recording started


def next_view(before: BarView, snapshot: CompanionSnapshot, heard: DictationView) -> BarView:
    """What there is to tell now, after `before`."""
    state = snapshot.tray_state
    if state == "recording":
        kind: BarKind = "opening" if heard.phase == "opening" else "listening"
        return BarView(kind, heard.text, heard.stable, snapshot.recording_since)
    if state == "transcribing":
        words = heard.text or before.text
        return BarView("writing", words, len(words), before.since)
    if before.kind == "off" or state in ("thinking", "speaking"):  # Claude's answer has its own window
        return BarView()
    if snapshot.outcome == "copying":  # the engine is done, and the clipboard is not yet
        return BarView("writing", before.text, len(before.text), before.since)
    return BarView(snapshot.outcome or "off")


class DictationBar(QObject):
    """Shows the strip while something is dictated."""

    _heard_posted = Signal(object)
    _level_posted = Signal(float)

    def __init__(
        self,
        live: LiveService | None,
        look: Callable[[], DictationBarLook],
        keys: Callable[[str | None], str],
        parent: QObject | None = None,
    ) -> None:
        """`keys` tells the shortcut that ends the dictation of a flow, as people write it."""
        super().__init__(parent)
        self._live = live
        self._look = look
        self._keys = keys
        self._snapshot = CompanionSnapshot()
        self._told = self._heard = DictationView()
        self._view = BarView()
        self._stopped = False
        self._deaf: Callable[[], None] | None = None
        self.strip: DictationStrip | None = None
        self._heard_posted.connect(self._on_heard, Qt.ConnectionType.QueuedConnection)
        self._level_posted.connect(self._on_level, Qt.ConnectionType.QueuedConnection)
        self._leave = live.subscribe(self._listen) if live is not None else None

    @property
    def view(self) -> BarView:
        return self._view

    def show_snapshot(self, snapshot: CompanionSnapshot) -> None:
        self._snapshot = snapshot
        self._refresh()

    def retranslate(self) -> None:
        """Its words are read again at every picture. Its name, which a screen reader says, is kept."""
        if self.strip is not None:
            self.strip.setWindowTitle(_("Dictation"))

    def stop(self) -> None:
        self._stopped = True
        if self._leave is not None:
            self._leave()
            self._leave = None
        self._listen_to_level(False)
        if self.strip is not None:
            self.strip.close()
            self.strip.deleteLater()
            self.strip = None

    # --- the live service, in its own thread --------------------------------------------------------

    def _listen(self, snapshot: LiveSnapshot) -> None:
        if snapshot.dictation != self._told:
            self._told = snapshot.dictation
            self._heard_posted.emit(snapshot.dictation)

    def _hear(self, sound: LiveSound) -> None:
        if isinstance(sound, Level):
            self._level_posted.emit(sound.mic)

    # --- the thread of the interface ----------------------------------------------------------------

    @Slot(object)
    def _on_heard(self, heard: DictationView) -> None:
        self._heard = heard
        self._refresh()

    @Slot(float)
    def _on_level(self, level: float) -> None:
        if self.strip is not None:
            self.strip.set_level(level)

    def _refresh(self) -> None:
        if self._stopped:
            return
        look = self._look()
        view = next_view(self._view, self._snapshot, self._heard) if look != "off" else BarView()
        if view == self._view:
            return
        self._view = view
        self._listen_to_level(view.kind in ("opening", "listening"))
        if self.strip is None:
            if view.kind == "off":
                return
            self.strip = DictationStrip()
        self.strip.tell(view, fox=look == "fox", keys=self._keys(self._snapshot.flow))

    def _listen_to_level(self, wanted: bool) -> None:
        if wanted and self._deaf is None and self._live is not None:
            self._deaf = self._live.subscribe_sound(self._hear)
        elif not wanted and self._deaf is not None:
            self._deaf()
            self._deaf = None


class DictationStrip(QWidget):
    """The strip on the screen. It never takes the keyboard nor the mouse."""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setObjectName("dictationStrip")
        self.setWindowTitle(_("Dictation"))
        self.resize(int(WIDEST + 2 * _AROUND), int(_HEADROOM + HEIGHT + _AROUND))
        self._font = _font(15.0)
        self._clock_font = _font(12.5)
        self._measure = QFontMetricsF(self._font)
        self._digits = QFontMetricsF(self._clock_font).horizontalAdvance("00:00")
        self._random = random.Random()

        self._view = BarView()
        self._keys = ""
        self._with_fox = False
        self._still = False  # the person does not want things to move
        self._level = self._loudness = 0.0
        self._here = 0.0  # 0 gone .. 1 on the screen
        self._leaves_at = math.inf
        self._width = 0.0
        self._lag = 0.0  # how far the end of the words still is from its place
        self._whole = 0.0  # width of all the words
        self._fresh: list[tuple[int, float]] = []  # words that appeared: where they start, and when
        self._drawn = 0.0  # how much of the check mark
        self._peek = 0.0  # 0 the fox is behind the strip .. 1 it looks over the edge
        self._face: Face = "awake"
        self._face_before: Face = "awake"
        self._face_since = 0.0
        self._blink_at = 2.0
        self._now = 0.0
        self._watch = QElapsedTimer()
        self._timer = QTimer(self, interval=_FRAME_MS)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)

    # --- what it is told ----------------------------------------------------------------------------

    def tell(self, view: BarView, *, fox: bool, keys: str) -> None:
        before, self._view = self._view, view
        self._keys = keys
        self._with_fox = fox
        if view.kind == "off":
            self._leaves_at = min(self._leaves_at, self._now)
            return
        self._leaves_at = self._now + _STAYS_S.get(view.kind, math.inf)
        if view.kind != before.kind:
            self._drawn = 0.0
        self._take_words(before.text if before.kind not in _OVER else "", view.text)
        if not self.isVisible():
            self._appear()

    def set_level(self, level: float) -> None:
        self._level = max(0.0, min(1.0, level))

    def words(self) -> str:
        """The words on the strip."""
        view = self._view
        if view.kind == "copied":
            return _("Copied. Press {keys} where you want it").format(keys="Ctrl+V")
        if view.kind == "nothing":
            return _("I didn't hear anything")
        if view.kind == "not_copied":
            return _("I couldn't copy it. The text is safe in VoiceMate")
        if view.text:
            return view.text
        if view.kind == "writing":
            return _("Writing it down…")
        if view.kind == "opening":
            return _("Getting the microphone ready…")
        if self._keys:
            return _("Speak, and press {keys} when you are done").format(keys=self._keys)
        return _("Speak, I'm listening")

    def advance(self, seconds: float) -> None:
        """Moves everything on by this much time."""
        while seconds > 0:
            step = min(seconds, 0.02)
            self._advance(step)
            seconds -= step

    def hideEvent(self, event: QHideEvent) -> None:
        self._timer.stop()
        super().hideEvent(event)

    # --- time ---------------------------------------------------------------------------------------

    def _appear(self) -> None:
        self._still = not animations_wanted()
        self._here = 1.0 if self._still else 0.0
        self._peek = 1.0 if self._still else 0.0
        self._width = self._wanted_width()
        self._lag = self._level = self._loudness = 0.0
        self._face = self._face_before = "awake"
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        room = screen.availableGeometry()
        self.move(
            room.center().x() - self.width() // 2,
            int(room.bottom() + 1 - _ABOVE_TASKBAR - HEIGHT - _HEADROOM),
        )
        self.show()
        self.raise_()
        self._watch.start()
        self._timer.start()

    @Slot()
    def _tick(self) -> None:
        self.advance(min(0.1, self._watch.restart() / 1000))
        if self._here <= 0 and self._now >= self._leaves_at:
            self._view = BarView()
            self._fresh = []
            self.hide()
            return
        self.update()

    def _advance(self, dt: float) -> None:
        self._now += dt
        leaving = self._now >= self._leaves_at
        if self._still:
            self._here = 0.0 if leaving else 1.0
            self._width, self._lag, self._drawn = self._wanted_width(), 0.0, 1.0
            self._peek = 1.0
        else:
            self._here = max(0.0, min(1.0, self._here + dt * (-6.0 if leaving else 6.5)))
            self._width = _near(self._width, self._wanted_width(), dt, 14)
            self._lag = _near(self._lag, 0.0, dt, 11)
            self._drawn = min(1.0, self._drawn + dt * 4.2)
            self._peek = _near(self._peek, 0.0 if leaving else 1.0, dt, 20 if leaving else 9)
        loud = self._level if self._view.kind == "listening" else 0.0
        self._loudness = _near(self._loudness, loud, dt, 26 if loud > self._loudness else 9)
        self._fresh = [(start, born) for start, born in self._fresh if self._now - born < _FRESH_S]
        self._look_alive()

    def _look_alive(self) -> None:
        moods: dict[BarKind, Face] = {
            "writing": "reading",
            "copied": "happy",
            "nothing": "sorry",
            "not_copied": "sorry",
        }
        face = moods.get(self._view.kind, "awake")
        if face == "awake" and not self._still:
            since = self._now - self._blink_at
            if since > 0.21:
                self._blink_at = self._now + self._random.uniform(1.6, 4.6)
            elif since > 0:
                face = "shut" if 0.05 < since < 0.14 else "half"
        if face != self._face:
            self._face_before, self._face, self._face_since = self._face, face, self._now

    # --- the words ----------------------------------------------------------------------------------

    def _take_words(self, before: str, now: str) -> None:
        if now == before:
            return
        same = next(
            (k for k, (a, b) in enumerate(zip(before, now, strict=False)) if a != b), min(len(before), len(now))
        )
        self._fresh = [(start, born) for start, born in self._fresh if start < same]
        if len(now) > same:
            self._fresh.append((same, self._now))
        whole = self._measure.horizontalAdvance(now)
        room = self._room()
        if before and whole > room:
            self._lag = max(-60.0, min(240.0, self._lag + whole - max(self._whole, room)))
        self._whole = whole

    def _room(self) -> float:
        """For the words, at the widest."""
        return WIDEST - self._sides()

    def _sides(self) -> float:
        clock = self._digits + 14 if self._view.kind in ("opening", "listening", "writing") else 0.0
        return 20 + _WAVE + 13 + clock + 22

    def _begin(self) -> float:
        """Where the words begin, from the place of the first one: before it once they do not fit.

        The strip takes a moment to grow; until then it covers the end of the words, not the beginning.
        """
        return self._room() + self._lag - self._whole if self._whole > self._room() else 0.0

    def _wanted_width(self) -> float:
        words: float = self._measure.horizontalAdvance(self.words())
        return min(WIDEST, words + self._sides() + 1)

    # --- painting -----------------------------------------------------------------------------------

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.TextAntialiasing
            | QPainter.RenderHint.SmoothPixmapTransform
        )
        here = _smooth(self._here)
        painter.setOpacity(here)
        painter.translate(0, (1 - here) * 14)
        pill = QRectF((self.width() - self._width) / 2, _HEADROOM, self._width, HEIGHT)
        around = QPainterPath()  # what is behind the strip does not show through it while it appears
        around.addRect(QRectF(self.rect()))
        around.addRoundedRect(pill, HEIGHT / 2, HEIGHT / 2)
        painter.save()
        painter.setClipPath(around)
        if self._with_fox:
            self._paint_fox(painter, pill)
        self._paint_shadow(painter, pill)
        painter.restore()
        self._paint_pill(painter, pill)
        if self._with_fox:
            self._paint_paws(painter, pill)
        self._paint_mark(painter, QRectF(pill.x() + 20, pill.y(), _WAVE, HEIGHT))
        inside = pill.adjusted(20 + _WAVE + 13, 0, -22, 0)
        if self._view.kind in ("opening", "listening", "writing"):
            self._paint_clock(painter, inside)
            inside.setRight(inside.right() - self._digits - 14)
        self._paint_words(painter, inside)
        painter.end()

    def _paint_fox(self, painter: QPainter, pill: QRectF) -> None:
        """Its head, behind the strip."""
        up = _smooth(self._peek)
        beat = 0.0 if self._still else 2.2 * self._loudness + 0.7 * math.sin(self._now * 1.9)
        hop = 0.0 if self._still or self._view.kind != "copied" else 7 * math.sin(math.pi * min(1.0, self._drawn))
        painter.save()
        above = QRectF(0, 0, self.width(), pill.y() + HEIGHT / 2)
        painter.setClipRect(above, Qt.ClipOperation.IntersectClip)
        painter.translate(_foxes_place(pill), pill.y() + _CHIN + (1 - up) * _HEADROOM - beat - hop)
        if not self._still:
            painter.rotate(1.6 * math.sin(self._now * 0.83) + 1.1 * math.sin(self._now * 1.37 + 1))
        opacity = painter.opacity()
        in_place = {self._face, self._face_before} <= _SAME_POSE
        fade = 1.0 if self._still else min(1.0, (self._now - self._face_since) / (0.06 if in_place else 0.12))
        for face, share in ((self._face_before, float(fade < 1) if in_place else 1 - fade), (self._face, fade)):
            picture = _picture(face)
            if share > 0 and not picture.isNull():
                painter.setOpacity(opacity * share)
                tall = _FOX * picture.height() / picture.width()
                painter.drawPixmap(QRectF(-_FOX / 2, -tall, _FOX, tall), picture, QRectF(picture.rect()))
        painter.restore()

    def _paint_paws(self, painter: QPainter, pill: QRectF) -> None:
        """They hold on to the edge, in front of it."""
        holds = _smooth((self._peek - 0.3) / 0.35)
        picture = _picture("paws")
        if holds <= 0 or picture.isNull():
            return
        painter.save()
        painter.setOpacity(painter.opacity() * holds)
        tall = _FOX * picture.height() / picture.width()
        top = pill.y() + _CLAWS - tall - (1 - holds) * 9
        painter.drawPixmap(QRectF(_foxes_place(pill) - _FOX / 2, top, _FOX, tall), picture, QRectF(picture.rect()))
        painter.restore()

    def _paint_shadow(self, painter: QPainter, pill: QRectF) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor.fromRgbF(0.03, 0.02, 0.07, 0.017))
        for k in range(14):
            grow = 0.5 + k * 1.75
            shadow = pill.adjusted(-grow, 7 - grow * 0.55, grow, 7 + grow)
            painter.drawRoundedRect(shadow, shadow.height() / 2, shadow.height() / 2)

    def _paint_pill(self, painter: QPainter, pill: QRectF) -> None:
        painter.setBrush(_PILL)
        painter.setPen(QPen(_LINE, 1))
        painter.drawRoundedRect(pill.adjusted(0.5, 0.5, -0.5, -0.5), HEIGHT / 2, HEIGHT / 2)

    def _paint_mark(self, painter: QPainter, room: QRectF) -> None:
        middle = room.center()
        if self._view.kind == "copied":
            painter.setPen(QPen(_MINT, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(_check(middle, _smooth(self._drawn)))
            return
        colour = QLinearGradient(room.left(), 0, room.right(), 0)
        colour.setColorAt(0, _CORAL)
        colour.setColorAt(1, _VIOLET)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(colour))
        for k in range(5):
            tall = 5 + 19 * self._bar(k)
            painter.drawRoundedRect(QRectF(room.x() + k * 6.75, middle.y() - tall / 2, 4, tall), 2, 2)

    def _bar(self, k: int) -> float:
        """How tall one of the five bars is, 0 to 1."""
        kind, t = self._view.kind, 0.0 if self._still else self._now
        if kind in ("nothing", "not_copied"):
            return 0.0
        if kind == "writing":
            return 0.32 * max(0.0, math.sin(t * 6.5 - k * 0.85)) ** 2
        shape = (0.55, 0.85, 1.0, 0.80, 0.50)[k]
        breath = 0.07 + 0.05 * math.sin(t * 2.4 - k * 0.7)
        dance = 0.72 + 0.28 * math.sin(t * (9.5 + 1.7 * k) + k * 2.1)
        return min(1.0, breath + 1.25 * self._loudness * shape * dance)

    def _paint_clock(self, painter: QPainter, room: QRectF) -> None:
        if self._view.since is None:
            return
        seconds = max(0, int(time.time() - self._view.since))
        painter.setFont(self._clock_font)
        painter.setPen(_FAINT)
        painter.drawText(
            room, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{seconds // 60}:{seconds % 60:02d}"
        )

    def _paint_words(self, painter: QPainter, room: QRectF) -> None:
        painter.setFont(self._font)
        middle = room.center().y() + (self._measure.ascent() - self._measure.descent()) / 2
        if not self._view.text or self._view.kind in _OVER:
            painter.setPen(_INK if self._view.kind in ("copied", "not_copied") else _FAINT)
            painter.drawText(QPointF(room.x(), middle), self.words())
            return
        text = self._view.text
        first = max(0, len(text) - 240)
        x = room.x() + self._begin() + self._measure.horizontalAdvance(text[:first])
        painter.save()
        painter.setClipRect(room.adjusted(-1, 0, 1, 0))
        cuts = sorted({first, len(text), *(c for c in (self._view.stable, *(f for f, _b in self._fresh)) if first < c)})
        opacity = painter.opacity()
        for start, end in zip(cuts, cuts[1:], strict=False):
            born = max((b for f, b in self._fresh if f <= start), default=-math.inf)
            alpha = 1.0 if self._still else _smooth((self._now - born) / _FRESH_S)
            painter.setOpacity(opacity * alpha * (1.0 if end <= self._view.stable else 0.64))
            painter.setPen(_INK)
            painter.drawText(QPointF(x, middle), text[start:end])
            x += self._measure.horizontalAdvance(text[start:end])
        painter.restore()
        if self._begin() < 0:  # the words that leave fade into the strip
            fade = QLinearGradient(room.x() - 1, 0, room.x() + 44, 0)
            fade.setColorAt(0, _PILL)
            fade.setColorAt(1, QColor(_PILL.red(), _PILL.green(), _PILL.blue(), 0))
            painter.fillRect(QRectF(room.x() - 1, room.y() + 4, 45, HEIGHT - 8), QBrush(fade))


@cache
def _picture(name: Peek) -> QPixmap:
    return QPixmap(str(_PICTURES / f"peek-{name}.webp"))


def _foxes_place(pill: QRectF) -> float:
    """The middle of the fox, near the beginning of the strip."""
    left: float = pill.x()
    return left + 20 + _FOX / 2


def _font(pixels: float) -> QFont:
    font = QFont(["Segoe UI Variable Text", "Segoe UI", "Noto Sans"])
    font.setPixelSize(round(pixels))
    return font


def _smooth(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def _near(now: float, goal: float, dt: float, speed: float) -> float:
    return goal + (now - goal) * math.exp(-dt * speed)


def _check(middle: QPointF, share: float) -> QPainterPath:
    """A check mark, as far as it is drawn."""
    points = [middle + QPointF(-9, 0.5), middle + QPointF(-3, 6.5), middle + QPointF(9, -6)]
    path = QPainterPath(points[0])
    for (a, b), (starts, ends) in zip(zip(points, points[1:], strict=False), ((0.0, 0.35), (0.35, 1.0)), strict=True):
        part = max(0.0, min(1.0, (share - starts) / (ends - starts)))
        if part > 0:
            path.lineTo(a + (b - a) * part)
    return path
