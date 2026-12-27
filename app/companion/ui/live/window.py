"""The windows of the live conversation: one with everything in it, or just the fox on the taskbar.

They share one QML engine and one `Stage`. Nothing of Qt Quick is loaded before the first one opens,
and everything is given back a while after the last one closes.
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final, cast

from PySide6.QtCore import (
    Property,
    QMetaObject,
    QObject,
    QPoint,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QCursor, QGuiApplication, QRegion, QScreen, QWindow
from PySide6.QtQml import QJSValue, QQmlEngine, QQmlError, qmlRegisterType
from PySide6.QtQuick import QQuickView
from shiboken6 import isValid

from app.companion.contract import LiveLook
from app.companion.live.contract import LiveService
from app.companion.ui.icons import brand_mark
from app.companion.ui.live import labels
from app.companion.ui.live.fox.item import FoxItem
from app.companion.ui.live.frame import OURS, FramedView
from app.companion.ui.live.pace import Pace
from app.companion.ui.live.setup import Setup
from app.companion.ui.live.stage import Stage
from app.companion.ui.live.welcome import Welcome
from app.companion.ui.motion import animations_wanted
from app.i18n import _, active_language

log = logging.getLogger(__name__)

QML: Final = Path(__file__).resolve().parent / "qml"
SIZE: Final = QSize(1280, 800)
SMALLEST: Final = QSize(380, 520)
FLOATING: Final = QSize(420, 640)  # with room for a question over the fox
_NAME: Final = "VoiceMate"
_KEEP_MS: Final = 120_000  # the hidden windows, before the memory is given back
_WATCH_MS: Final = 2_000
_DRAG_PX: Final = 6


class LiveShell(QObject):
    """`shell` in QML: what the content may ask of the window it is in."""

    look_changed = Signal()
    theme_changed = Signal()

    show_asked = Signal(str)
    close_asked = Signal()
    dismissed = Signal()
    left_ = Signal()
    shape_changed = Signal(object)
    window_changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._look: LiveLook = "window"
        self._from = QPoint()
        self._window_x = 0
        self._sliding = False
        self._over_maximise = False
        self.room: FramedView | None = None
        self.floating: QWindow | None = None
        QGuiApplication.styleHints().colorSchemeChanged.connect(self.theme_changed)

    def set_look(self, look: LiveLook) -> None:
        if look != self._look:
            self._look = look
            self.look_changed.emit()

    look = Property(str, lambda self: self._look, notify=look_changed)
    dark = Property(
        bool,
        lambda _self: QGuiApplication.styleHints().colorScheme() != Qt.ColorScheme.Light,
        notify=theme_changed,
    )
    motion = Property(float, lambda _self: 1.0 if animations_wanted() else 0.0, notify=theme_changed)

    @Slot(str)
    def show(self, look: str) -> None:
        self.show_asked.emit(look)

    @Slot()
    def close(self) -> None:
        self.close_asked.emit()

    @Slot()
    def dismiss(self) -> None:
        """Out of the way until it is called again; it may go on waiting for its phrase."""
        self.dismissed.emit()

    @Slot()
    def left(self) -> None:
        """The fox is out of sight: its window can go."""
        self.left_.emit()

    @Slot(QRectF, QRectF)
    def shape(self, fox: QRectF, bubble: QRectF) -> None:
        self.shape_changed.emit([zone.toAlignedRect() for zone in (fox, bubble) if not zone.isEmpty()])

    # --- the title of the big window, that we draw ---------------------------------------------------

    def frame(self, room: FramedView) -> None:
        self.room = room
        room.activeChanged.connect(self.window_changed)
        room.visibilityChanged.connect(self.window_changed)
        room.maximise_asked.connect(self.maximise)
        room.over_maximise.connect(self._over)

    def _over(self, over: bool) -> None:
        self._over_maximise = over
        self.window_changed.emit()

    def _is_maximised(self) -> bool:
        return self.room is not None and self.room.visibility() == QWindow.Visibility.Maximized

    captioned = Property(bool, lambda _self: OURS, constant=True)
    active = Property(bool, lambda self: self.room is not None and self.room.isActive(), notify=window_changed)
    maximised = Property(bool, _is_maximised, notify=window_changed)
    overMaximise = Property(bool, lambda self: self._over_maximise, notify=window_changed)  # noqa: N815 (QML)

    @Slot()
    def minimise(self) -> None:
        if self.room is not None:
            self.room.showMinimized()

    @Slot()
    def maximise(self) -> None:
        if self.room is not None:
            (self.room.showNormal if self._is_maximised() else self.room.showMaximized)()

    @Slot(QRectF, QRectF)
    def caption(self, title: QRectF, maximise: QRectF) -> None:
        """Where the content drags the window, and where its maximise button is."""
        if self.room is not None:
            self.room.title_zone, self.room.maximise_zone = title, maximise

    # --- the fox walks along the taskbar ----------------------------------------------------------

    @Slot()
    def grab(self) -> None:
        self._sliding = False
        self._from = QCursor.pos()
        self._window_x = self.floating.x() if self.floating is not None else 0

    @Slot(result=bool)
    def slide(self) -> bool:
        """With every move of the mouse; False while it is still a click."""
        moved = QCursor.pos().x() - self._from.x()
        if self.floating is None or (not self._sliding and abs(moved) < _DRAG_PX):
            return False
        self._sliding = True
        stand(self.floating, self._window_x + moved, QGuiApplication.screenAt(QCursor.pos()) or self.floating.screen())
        return True


class LiveWindows(QObject):
    """Shows the conversation the way the person chose. When is decided by host.py."""

    def __init__(
        self,
        service: LiveService,
        setup: Setup,
        remedy: Callable[[labels.Remedy], None],
        failed: Callable[[], None],
        *,
        placement: Path,
        parent: QObject | None = None,
    ) -> None:
        """`failed`: it cannot be drawn on this computer; `placement` is where the windows stood."""
        super().__init__(parent)
        self._service = service
        self._setup = setup
        self._remedy = remedy
        self._failed = failed
        self._placement = placement
        self._look: LiveLook = "window"
        self._dismissed = False
        self._engine: QQmlEngine | None = None
        self._stage: Stage | None = None
        self._welcome: Welcome | None = None
        self._shell: LiveShell | None = None
        self._words = _Words(self)
        self._pace = Pace(self)
        self._room: FramedView | None = None
        self._floating: QQuickView | None = None
        self._zones: list[QRect] = []
        self._shrink = _timer(self, 900, self._apply_shape)
        self._forget = _timer(self, _KEEP_MS, self.release)
        self._watch = QTimer(self, interval=_WATCH_MS)
        self._watch.timeout.connect(self._make_way)

    # --- what the app asks ------------------------------------------------------------------------

    @property
    def visible(self) -> bool:
        return any(window is not None and _on_screen(window) for window in (self._room, self._floating))

    @property
    def active(self) -> bool:
        """The person is using the window."""
        return self._room is not None and self._room.isActive()

    def present(self, look: LiveLook | None = None, *, focus: bool = True, page: str = "") -> None:
        """`focus=False`: it was called by voice, the person may be typing somewhere else.
        `page`: of the settings. They, and the first meeting, need the whole window."""
        look = look or (self._look if self.visible else self._setup.live.look)
        meets = not self._setup.live.welcomed and self._quiet()
        if look == "floating" and (page or meets):
            look = "window"
        self._forget.stop()
        self._dismissed = False
        stage, shell = self._ready()
        self._look = look
        shell.set_look(look)
        if look == "floating":
            self._show_floating(stage)
            if self._room is not None:
                self._room.hide()
            self._turn("")
            return
        room = self._room or self._build_room(shell)
        if meets and self._welcome is not None:
            self._welcome.begin()  # before it is seen: the first picture already has everything in its place
        elif page:
            self._turn(page)
        self._show_room(room, look, focus)
        self._hide_floating()

    def wait(self) -> None:
        """It waits for its phrase: the fox sleeps behind the taskbar, unless it was sent away."""
        if not self.visible and not self._dismissed:
            self.present("floating", focus=False)

    def tell(self, news: str) -> bool:
        """The fox comes up with something to say, or to ask. False: it cannot appear now, or the window
        is there, that the person left open."""
        if self._dismissed or _full_screen_state() or (self._room is not None and _on_screen(self._room)):
            return False
        self.present("floating", focus=False)
        self._ready()[0].tell(news)
        return True

    def close(self) -> None:
        """The person closed it: the microphone closes too."""
        if self._welcome is not None:
            self._welcome.pause(True)
        if self._stage is not None:
            self._stage.hush()
        self._service.rest()
        if self._room is not None:
            self._room.hide()
        self._turn("")
        self._idle()

    def retranslate(self) -> None:
        """The interface speaks another language: every word is read again."""
        self._words.changed.emit()
        if self._stage is not None:
            self._stage.retranslate()
        self._setup.retranslate()

    def release(self) -> None:
        """Gives the memory back. The next `present` builds everything again."""
        self._forget.stop()
        self._watch.stop()
        self._remember()
        self._setup.visit("")
        for window in (self._room, self._floating):
            if window is not None:
                window.hide()
                _forget_graphics(_foxes(window))
                window.destroy()
                window.setSource(QUrl())  # what its content reads may be gone before the window is
                window.deleteLater()
        if self._stage is not None:
            self._stage.detach()
        for owned in (self._engine, self._welcome, self._stage, self._shell):  # the engine reads the others
            if owned is not None:
                owned.deleteLater()
        self._room = self._floating = self._engine = self._welcome = self._stage = self._shell = None

    # --- building ---------------------------------------------------------------------------------

    def _ready(self) -> tuple[Stage, LiveShell]:
        if self._stage is not None and self._shell is not None:
            return self._stage, self._shell
        # The fox is drawn from Python: a drawing thread would only wait for the same interpreter lock.
        os.environ["QSG_RENDER_LOOP"] = "basic"  # `release` counts on one thread for everything
        qmlRegisterType(FoxItem, "VoiceMate.Live", 1, 0, "FoxPuppet")  # type: ignore[call-overload]
        self._engine = engine = QQmlEngine(self)
        engine.warnings.connect(_log_warnings)
        self._stage = stage = Stage(self._service, lambda: self._setup.live, self._remedy, parent=self)
        self._welcome = welcome = Welcome(self._setup, stage, self)
        welcome.pause(True)  # until it can be seen
        welcome.ended.connect(self._met)
        self._shell = shell = LiveShell(self)
        shell.show_asked.connect(self._switch)
        shell.close_asked.connect(self.close)
        shell.dismissed.connect(self._dismiss)
        shell.left_.connect(self._left)
        shell.shape_changed.connect(self._shape)
        context = engine.rootContext()
        context.setContextProperty("shell", shell)
        context.setContextProperty("mark", brand_mark())
        context.setContextProperty("stage", stage)
        context.setContextProperty("pulse", stage.pulse)
        context.setContextProperty("pace", self._pace)
        context.setContextProperty("setup", self._setup)
        context.setContextProperty("welcome", welcome)
        # What asks for a word also reads `language`, so that Qt asks for it again when that changes.
        # (Its type names a list next to the value, which the call does not give.)
        words = cast(QJSValue, engine.evaluate("(words) => (text) => words.language && words.tr(text)"))
        engine.globalObject().setProperty("_", words.call([engine.newQObject(self._words)]))
        return stage, shell

    def _view(self, view: QQuickView, file: str) -> None:
        view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        view.setSource(QUrl.fromLocalFile(str(QML / file)))
        if view.status() != QQuickView.Status.Ready:
            for error in view.errors():
                log.error("%s", error.toString())
            raise RuntimeError(f"{file} could not be loaded")
        # Without a listener Qt would end the whole app.
        view.sceneGraphError.connect(self._no_graphics, Qt.ConnectionType.QueuedConnection)
        pace = self._pace
        pace.tame(view)
        view.sceneGraphInitialized.connect(lambda: pace.drawn_with(view.rhi()), Qt.ConnectionType.DirectConnection)
        foxes = _foxes(view)
        view.sceneGraphInvalidated.connect(lambda: _forget_graphics(foxes), Qt.ConnectionType.DirectConnection)

    def _no_graphics(self, _error: object, message: str) -> None:
        log.error("no graphics for the conversation: %s", message)
        self._failed()

    def _switch(self, look: LiveLook) -> None:
        self.present(look)
        if look != "full":
            self._setup.put(look=look)

    def _quiet(self) -> bool:
        return not self._service.snapshot().view.open

    def _turn(self, page: str) -> None:
        """Opens a page of the settings; "" closes them. The first meeting ends by itself."""
        root = self._room.rootObject() if self._room is not None else None
        if root is not None and root.property("page") != "welcome":
            root.setProperty("page", page)

    def _met(self, talk: bool) -> None:
        """The first meeting is over: from now on it appears where the person chose."""
        if talk or not self._quiet():
            self.present(self._setup.live.look)
        if talk:
            self._service.talk()

    # --- the window with everything -----------------------------------------------------------------

    def _build_room(self, shell: LiveShell) -> FramedView:
        assert self._engine is not None
        room = FramedView(self._engine)
        room.setTitle(_NAME)
        room.setMinimumSize(SMALLEST)
        shell.frame(room)
        screen, area = self._place_of_room()
        room.setScreen(screen)
        room.resize(area.size())  # its content is born with this size, and never seen with another one
        self._view(room, "Room.qml")
        room.closed.connect(self.close)
        room.appeared.connect(self._seen)
        room.visibilityChanged.connect(self._room_visibility)
        room.place(area)
        self._room = room
        return room

    def _show_room(self, room: FramedView, look: LiveLook, focus: bool) -> None:
        if room.isVisible():
            self._seen()
        else:
            room.veil()
        room.setProperty("_q_showWithoutActivating", not focus)  # what QWidget does for the same wish
        if look == "full":
            room.showFullScreen()
        elif not _on_screen(room) or room.visibility() == QWindow.Visibility.FullScreen:
            room.showNormal()
        if focus:
            room.raise_()
            room.requestActivate()
        else:
            to_front(room)

    def _seen(self) -> None:
        """Now it may speak."""
        if self._welcome is not None:
            self._welcome.pause(False)

    def _room_visibility(self, visibility: QWindow.Visibility) -> None:
        room = self._room
        if room is None:
            return
        shown = visibility not in (QWindow.Visibility.Hidden, QWindow.Visibility.Minimized)
        room.rootObject().setProperty("alive", shown)
        if not shown:
            self._remember()

    def _place_of_room(self) -> tuple[QScreen, QRect]:
        kept = self._kept().get("room", {})
        screen = _screen(kept.get("screen", "")) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        width = min(_number(kept.get("width"), SIZE.width()), area.width() - 40)
        height = min(_number(kept.get("height"), SIZE.height()), area.height() - 60)
        x, y = area.x() + (area.width() - width) // 2, area.y() + (area.height() - height) // 2
        return screen, QRect(x, y, width, height)

    # --- the fox alone ------------------------------------------------------------------------------

    def _show_floating(self, stage: Stage) -> None:
        view = self._floating
        if view is None:
            assert self._engine is not None
            view = QQuickView(self._engine, None)  # type: ignore[call-overload]  # None is a window
            view.setTitle(stage.snapshot.name or _NAME)
            view.setFlags(
                Qt.WindowType.Tool
                | Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.WindowDoesNotAcceptFocus
                | Qt.WindowType.NoDropShadowWindowHint
            )
            view.setColor(Qt.GlobalColor.transparent)
            kept = self._kept().get("fox", {})
            screen = _screen(kept.get("screen", "")) or QGuiApplication.primaryScreen()
            view.setScreen(screen)
            area = screen.availableGeometry()
            stand(view, _number(kept.get("x"), area.right() - FLOATING.width() - 24), screen)
            self._view(view, "Floating.qml")
            self._floating = view
        if self._shell is not None:
            self._shell.floating = view
        _call(view.rootObject(), "arrive")
        self._watch.start()
        self._make_way()

    def _hide_floating(self) -> None:
        self._watch.stop()
        view = self._floating
        if view is not None and view.isVisible():
            self._remember()
            view.rootObject().setProperty("alive", False)
            view.hide()

    def _left(self) -> None:
        self._hide_floating()
        self._idle()

    def _dismiss(self) -> None:
        self._dismissed = True

    def _shape(self, zones: list[QRect]) -> None:
        """The mouse goes through the rest of the window. It grows at once, and shrinks when what was
        there has faded."""
        self._zones, before = zones, self._zones
        view = self._floating
        if view is None:
            return
        view.setMask(_region([*before, *zones]))
        self._shrink.start()

    def _apply_shape(self) -> None:
        if self._floating is not None:
            self._floating.setMask(_region(self._zones))

    def _make_way(self) -> None:
        """A film, a game or a presentation has the whole screen: the fox waits behind it."""
        view = self._floating
        if view is None:
            return
        busy = _full_screen_state()
        hide = busy == "presentation" or (busy == "busy" and self._quiet())
        view.rootObject().setProperty("alive", not hide)
        if hide == view.isVisible():
            view.setVisible(not hide)

    # --- memory -------------------------------------------------------------------------------------

    def _idle(self) -> None:
        self._remember()
        if not self.visible:
            self._forget.start()

    def _kept(self) -> dict[str, dict[str, Any]]:
        try:
            kept = json.loads(self._placement.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return (
            {name: place for name, place in kept.items() if isinstance(place, dict)} if isinstance(kept, dict) else {}
        )

    def _remember(self) -> None:
        room, fox = self._room, self._floating
        if room is None and fox is None:
            return
        kept = self._kept()
        if room is not None and room.windowState() == Qt.WindowState.WindowNoState and room.width() >= SMALLEST.width():
            kept["room"] = {"width": room.width(), "height": room.height(), "screen": room.screen().name()}
        if fox is not None:
            kept["fox"] = {"x": fox.x(), "screen": fox.screen().name()}
        try:
            self._placement.parent.mkdir(parents=True, exist_ok=True)
            self._placement.write_text(json.dumps(kept, indent=1), encoding="utf-8")
        except OSError:
            log.warning("the place of the windows was not kept", exc_info=True)


class _Words(QObject):
    """`_()` for QML: the same catalogs as the rest of the app."""

    changed = Signal()
    language = Property(str, lambda _self: active_language(), notify=changed)

    @Slot(str, result=str)
    def tr(self, text: str) -> str:  # type: ignore[override]  # QObject.tr belongs to another system
        return _(text)


def stand(window: QWindow, x: int, screen: QScreen) -> None:
    """On the taskbar of that screen, or on its lower edge. The fox is on the right of its window."""
    area, width = screen.availableGeometry(), FLOATING.width()
    height = min(FLOATING.height(), area.height())
    x = max(area.left() - width // 3, min(x, area.right() + 1 - width + 8))
    window.setGeometry(x, area.bottom() + 1 - height, width, height)


def to_front(window: QWindow) -> None:
    """Over the others without taking the keyboard: the person may be typing."""
    if sys.platform != "win32":
        window.raise_()
        return
    handle, keep = ctypes.c_void_p(int(window.winId())), 0x0001 | 0x0002 | 0x0010  # size, place, focus
    for level in (-1, -2):  # HWND_TOPMOST and back: Windows ignores a plain request from the background
        ctypes.windll.user32.SetWindowPos(handle, ctypes.c_void_p(level), 0, 0, 0, 0, keep)


def _on_screen(window: QWindow) -> bool:
    return bool(window.isVisible() and window.visibility() != QWindow.Visibility.Minimized)


def _number(kept: object, usual: int) -> int:
    return kept if isinstance(kept, int) else usual


def _region(zones: list[QRect]) -> QRegion:
    region = QRegion()
    for zone in zones:
        region = region.united(zone)
    return region


def _foxes(view: QQuickView) -> list[FoxItem]:
    root = view.rootObject()
    return root.findChildren(FoxItem) if root is not None else []


def _forget_graphics(foxes: list[FoxItem]) -> None:
    """While the device still exists: Python would let go of them later."""
    for fox in foxes:
        if isValid(fox):
            fox.forget_graphics()


def _call(root: QObject, method: str) -> None:
    QMetaObject.invokeMethod(root, method)  # type: ignore[call-overload]


def _screen(name: str) -> QScreen | None:
    return next((screen for screen in QGuiApplication.screens() if screen.name() == name), None)


def _timer(parent: QObject, ms: int, then: Callable[[], None]) -> QTimer:
    timer = QTimer(parent, interval=ms, singleShot=True)
    timer.timeout.connect(then)
    return timer


def _log_warnings(warnings: list[QQmlError]) -> None:
    for warning in warnings:
        log.warning("%s", warning.toString())


def _full_screen_state() -> str:
    """ "busy" under a full screen app, "presentation" while presenting, else ""."""
    if sys.platform != "win32":
        return ""
    state = ctypes.c_int(0)
    if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
        return ""
    return {2: "busy", 3: "busy", 4: "presentation"}.get(state.value, "")
