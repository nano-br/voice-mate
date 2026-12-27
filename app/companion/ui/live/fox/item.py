"""Shows the fox in a Qt Quick scene. What it does comes from an actor (acting.py), and what it looks like from a cloud
of soft tufts (fur.py, brush.py), so it is one solid animal that can turn all the way around.

The interface only moves the actor on (`advance`). How everything bent, and which tufts can be seen, is found out when
there is a picture to draw: a millisecond or two of sums, and the graphics card does the rest. The fur is a file of some
megabytes that all the foxes share. It is read away from the interface, and until it is there nothing shows (`ready`).
"""

from __future__ import annotations

import logging
import math
import os
import random
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Final

from PySide6.QtCore import Property, QObject, Signal, Slot
from PySide6.QtGui import QColor, QRhi, QRhiCommandBuffer, QRhiDepthStencilClearValue, QRhiDriverInfo
from PySide6.QtQuick import QQuickItem, QQuickRhiItem, QQuickRhiItemRenderer
from shiboken6 import isValid

from app.companion.ui.live.fox.acting import SHUT, Actor, Face, Mouth
from app.companion.ui.live.fox.skeleton import Pose

if TYPE_CHECKING:  # they need numpy, which nobody loads before there is a fox to show
    from app.companion.ui.live.fox.brush import Brush
    from app.companion.ui.live.fox.fur import Coat, Fur

log = logging.getLogger(__name__)

_given: Final[list[_FoxRenderer]] = []  # to Qt, that has not deleted them yet
_THREADS: Final = "OPENBLAS_NUM_THREADS"  # of what numpy counts with
_NOTICES_S: Final = 1.5  # how long it looks at what has just appeared
_REACH: Final = 0.80  # radians its neck turns to either side
_LEANS: Final = 0.16  # radians the whole fox turns to something at the edge of its window
_SHADOW: Final = 1.0  # how dark its shadow is, times that of the photographs

# A hand can turn it (`spin`).
_SPINS: Final = 3.4  # radians for a hand that moved as far as the fox is tall
_SLOWS: Final = 1.9  # how soon it stops when the hand lets go
_WAITS_S: Final = 1.6  # and how long it stays like that, before it turns to the person again
_RETURNS: Final = 3.2  # radians a second, for every radian that is left
_LOOKS_BACK: Final = (1.5, 2.4)  # turned farther than this it begins to look ahead, and then does so altogether
# How those that draw with the processor call themselves in OpenGL, which has no other way to tell.
_PROCESSORS: Final = ("llvmpipe", "softpipe", "swrast", "swiftshader")


class Wardrobe(threading.Thread):
    """Reads the fur once, for all the foxes there are. The window would stand still for it."""

    def __init__(self) -> None:
        super().__init__(name="fur of the fox", daemon=True)
        self.fur: Fur | None = None
        self.failed = False  # there is none, and there will not be one
        self._card = True
        self._told = threading.Event()

    def tell(self, card: bool) -> None:
        """The first fox is about to be drawn: with a graphics card, or by the processor, which gets a thinner fur."""
        if not self._told.is_set():
            self._card = card
            self._told.set()

    def run(self) -> None:
        try:
            _bring_numpy()
            self._told.wait()
            self.fur = _read(self._card)
        except Exception:  # noqa: BLE001 - whatever is wrong with the file, the rest of the window works without it
            self.failed = True
            log.exception("there is no fox to show")


def _bring_numpy() -> None:
    # Its sums are short: threads that wait for the next ones would only keep the processor busy.
    was = os.environ.get(_THREADS)
    os.environ[_THREADS] = "1"
    try:
        import numpy  # noqa: F401
    finally:
        if was is None:
            del os.environ[_THREADS]
        else:
            os.environ[_THREADS] = was
    from app.companion.ui.live.fox import brush  # noqa: F401  # its time goes here too


def _read(card: bool) -> Fur:
    from app.companion.ui.live.fox.fur import FILE, THIN, load_fur

    return load_fur(FILE if card else THIN)


class FoxItem(QQuickRhiItem):
    """`FoxPuppet` in QML. Whoever shows it calls `advance` for every frame."""

    act_changed = Signal()
    mood_changed = Signal()
    look_changed = Signal()
    source_changed = Signal()
    ready_changed = Signal()

    wardrobe: Wardrobe | None = None  # shared: the file is read once

    def __init__(self, parent: QQuickItem | None = None) -> None:
        super().__init__(parent)
        if FoxItem.wardrobe is None:
            FoxItem.wardrobe = Wardrobe()
            FoxItem.wardrobe.start()
        self._wardrobe = FoxItem.wardrobe
        self._actor = Actor(seed=random.randrange(1 << 16))
        self._actor.reach = -_REACH, _REACH
        self._rim = QColor("white")
        self._rim_strength = 1.0
        self._focus = (0.0, 0.0)
        self._watching = False
        self._turn = 0.0  # of the whole fox to what it looks at
        self._spin = self._spun = 0.0  # what a hand did, now and in the last picture
        self._speed = 0.0
        self._held = False
        self._alone = 0.0  # seconds since the hand let go
        self._ready = self._failed = False
        self._renderer: _FoxRenderer | None = None
        self._source: QObject | None = None
        self.voice: Callable[[], tuple[Mouth, float]] = lambda: (SHUT, 0.0)
        self.setAlphaBlending(True)
        self.setSampleCount(1)  # nothing in a fur has an edge
        self.pose, self.face = self._actor.step(0.0)

    def createRenderer(self) -> QQuickRhiItemRenderer:  # noqa: N802 (Qt)
        """Qt deletes it, together with its scene. PySide does not know that, and would do it too as soon as nothing
        here remembers it: twice the same memory, and the app is gone."""
        self._renderer = _FoxRenderer()
        _given[:] = [*(one for one in _given if isValid(one)), self._renderer]
        return self._renderer

    # --- what QML sets --------------------------------------------------------------------------

    def _get_act(self) -> str:
        return self._actor.act

    def _set_act(self, act: str) -> None:
        if act and act != self._actor.act:  # nothing yet, or no longer, while its window comes and goes
            self._actor.act = act  # type: ignore[assignment]  # QML only has strings
            self.act_changed.emit()

    act = Property(str, _get_act, _set_act, notify=act_changed)

    def _get_mood(self) -> str:
        return self._actor.mood

    def _set_mood(self, mood: str) -> None:
        if mood != self._actor.mood:
            self._actor.mood = mood  # type: ignore[assignment]  # QML only has strings
            self.mood_changed.emit()

    mood = Property(str, _get_mood, _set_mood, notify=mood_changed)

    def _get_rim(self) -> QColor:
        return self._rim

    def _set_rim(self, colour: QColor) -> None:
        self._rim = colour
        self.look_changed.emit()

    rim = Property(QColor, _get_rim, _set_rim, notify=look_changed)

    def _get_rim_strength(self) -> float:
        return self._rim_strength

    def _set_rim_strength(self, strength: float) -> None:
        self._rim_strength = strength
        self.look_changed.emit()

    rimStrength = Property(float, _get_rim_strength, _set_rim_strength, notify=look_changed)  # noqa: N815 (QML)

    def _get_source(self) -> QObject | None:
        return self._source

    def _set_source(self, source: QObject | None) -> None:
        self._source = source  # kept alive
        self.voice = getattr(source, "voice", lambda: (SHUT, 0.0))
        self.source_changed.emit()

    # whoever knows the mouth and the loudness of now: an object with `voice()`
    source = Property(QObject, _get_source, _set_source, notify=source_changed)

    def _get_ready(self) -> bool:
        return self._ready

    ready = Property(bool, _get_ready, notify=ready_changed)  # there is a fox to see

    def _get_failed(self) -> bool:
        return self._failed

    failed = Property(bool, _get_failed, notify=ready_changed)  # nor will there be one

    # --- what QML asks --------------------------------------------------------------------------

    @Slot(float, float)
    def look(self, x: float, y: float) -> None:
        """Towards something in the window: -1..1 from the middle of the fox, y up."""
        self._focus = (max(-1.0, min(1.0, x)), max(-1.0, min(1.0, y)))
        self._watching = True

    @Slot()
    def lookAway(self) -> None:  # noqa: N802 (QML)
        self._watching = False

    @Slot(float, float)
    def notice(self, x: float, y: float) -> None:
        """Something appeared there, told like for `look`: it turns to it for a moment."""
        self._actor.show(max(-1.0, min(1.0, x)), max(-1.0, min(1.0, y)), _NOTICES_S)

    @Slot(str)
    def play(self, clip: str) -> None:
        self._actor.play(clip)  # type: ignore[arg-type]  # QML only has strings

    @Slot()
    def nod(self) -> None:
        self._actor.nod()

    @Slot()
    def startle(self) -> None:
        self._actor.startle()

    @Slot(float)
    def spin(self, way: float) -> None:
        """A hand turns it: how far it moved to the right, in heights of the fox."""
        self._held = True
        self._spin += _SPINS * way

    @Slot()
    def letGo(self) -> None:  # noqa: N802 (QML)
        """The hand is gone. It goes on turning for a while, and then faces the person again."""
        self._held = False
        self._alone = 0.0

    @Slot(float)
    def advance(self, seconds: float) -> None:
        actor, seconds = self._actor, min(0.1, max(0.0, seconds))
        actor.mouth, actor.level = self.voice()
        actor.focus = self._focus if self._watching else None
        goal = _LEANS * self._focus[0] if self._watching else 0.0
        self._turn += (goal - self._turn) * min(1.0, seconds * 3)
        self._turned_by_hand(seconds)
        self.pose, self.face = actor.step(seconds)
        self.pose.yaw = self._turn + self._spin
        self.pose.head_yaw = self._looking_back(self.pose.head_yaw)
        if not self._ready and not self._failed:
            self._ready, self._failed = self._wardrobe.fur is not None, self._wardrobe.failed
            if self._ready or self._failed:
                self.ready_changed.emit()
        self.update()

    def _turned_by_hand(self, seconds: float) -> None:
        if self._held:
            if seconds > 0:
                self._speed += ((self._spin - self._spun) / seconds - self._speed) * min(1.0, seconds * 18)
        elif self._spin or self._speed:
            self._alone += seconds
            self._speed *= math.exp(-_SLOWS * seconds)
            if self._alone > _WAITS_S:
                left = math.remainder(self._spin, math.tau)  # the shorter way
                back = -_RETURNS * left * min(1.0, (self._alone - _WAITS_S) * 2)
                self._speed += (back - self._speed) * min(1.0, seconds * 8)
                if abs(left) < 0.002 and abs(self._speed) < 0.01:
                    self._spin = self._speed = 0.0
            self._spin += self._speed * seconds
        self._spun = self._spin

    def _looking_back(self, yaw: float) -> float:
        """While somebody turns it, it keeps its eyes on them as long as its neck allows."""
        aside = math.remainder(self._spin, math.tau)
        near, far = _LOOKS_BACK
        t = min(1.0, max(0.0, (far - abs(aside)) / (far - near)))
        return min(_REACH, max(-_REACH, yaw - aside * t * t * (3 - 2 * t)))

    # --- for the renderer -----------------------------------------------------------------------

    def fur(self, card: bool) -> Fur | None:
        """None as long as it is being read."""
        self._wardrobe.tell(card)
        return self._wardrobe.fur

    def light(self) -> tuple[float, float, float]:
        """The colour of the light behind it."""
        much = self._rim_strength
        return self._rim.redF() * much, self._rim.greenF() * much, self._rim.blueF() * much

    def forget_graphics(self) -> None:
        """On the drawing thread, before the graphics device goes away. What moves goes with it, also from here: PySide
        never lets go of an object that was made by QML, and some megabytes would stay behind with every window."""
        if self._renderer is not None:
            self._renderer.release()
            self._renderer = None


def has_card(rhi: QRhi) -> bool:
    """Or it is the processor that draws: there is no graphics card, or none with a driver that works."""
    info = rhi.driverInfo()  # what is read from it goes when it goes
    name = bytes(info.deviceName.data()).decode("ascii", "replace").lower()
    return info.deviceType != QRhiDriverInfo.DeviceType.CpuDevice and not any(some in name for some in _PROCESSORS)


class _FoxRenderer(QQuickRhiItemRenderer):
    def __init__(self) -> None:
        super().__init__()
        self._coat: Coat | None = None
        self._brush: Brush | None = None
        self._refused = False
        self._pose, self._face = Pose(), Face()
        self._rim = (0.0, 0.0, 0.0)

    def initialize(self, cb: QRhiCommandBuffer) -> None:
        """Qt tells that the device or the size is new. The brush sees by itself what that changes."""

    def synchronize(self, item: QQuickRhiItem) -> None:
        assert isinstance(item, FoxItem)
        self._pose, self._face, self._rim = item.pose, item.face, item.light()
        if self._brush is None and not self._refused:
            fur = item.fur(has_card(self.rhi()))
            if fur is not None:
                self._begin(fur)

    def _begin(self, fur: Fur) -> None:
        from app.companion.ui.live.fox.brush import Brush
        from app.companion.ui.live.fox.fur import Coat

        try:
            self._coat = Coat(fur)
            self._brush = Brush(self.rhi(), self._coat, outlined=has_card(self.rhi()))
        except RuntimeError:
            self._refuse()

    def render(self, cb: QRhiCommandBuffer) -> None:
        target = self.renderTarget()
        if self._brush is not None and self._coat is not None:
            from app.companion.ui.live.fox.fur import Light, framed

            size = target.pixelSize()
            view = framed(self._coat.fur.camera, self._coat.fur.photo, size.width(), size.height())
            try:
                self._brush.paint(cb, target, self._coat.take(self._pose, self._face, view, Light(self._rim, _SHADOW)))
            except RuntimeError:
                self._refuse()
            else:
                return
        cb.beginPass(target, QColor(0, 0, 0, 0), QRhiDepthStencilClearValue(1.0, 0))  # or old memory would be seen
        cb.endPass()

    def _refuse(self) -> None:
        log.exception("the fox cannot be drawn")  # the rest of the window works without it
        self.release()
        self._refused = True

    def release(self) -> None:
        """Python would destroy what is on the graphics card whenever it likes, perhaps after the device."""
        if self._brush is not None:
            self._brush.release()
        self._brush = self._coat = None
