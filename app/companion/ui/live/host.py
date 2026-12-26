"""The live conversation inside the app: when it appears, and what it tells while nobody is looking.

Nothing of Qt Quick is loaded until it has to be seen for the first time.
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable
from typing import TYPE_CHECKING, Final

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot

from app.companion import paths
from app.companion.contract import LiveSettings, Notification
from app.companion.live.contract import LiveModels, LiveService, LiveSnapshot, LiveTask, LiveView
from app.companion.ui import texts
from app.companion.ui.live import labels
from app.companion.ui.shell import Shell
from app.i18n import _

if TYPE_CHECKING:
    from app.companion.ui.live.setup import Setup
    from app.companion.ui.live.window import LiveWindows

log = logging.getLogger(__name__)

# The conversation may wake up to tell it by itself: only what it kept needs to be shown.
_TELL_MS: Final = 1_500
_SETTINGS: Final[dict[labels.Remedy, str]] = {"claude": "conversation", "devices": "sound"}
_WINDOWS_SETTINGS: Final[dict[labels.Remedy, str]] = {
    "sound": "ms-settings:sound",
    "privacy": "ms-settings:privacy-microphone",
}


class LiveHost(QObject):
    _posted = Signal(object)

    def __init__(
        self,
        shell: Shell,
        service: LiveService,
        notify: Callable[[Notification], None],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._shell = shell
        self._service = service
        self._notify = notify
        snapshot = service.snapshot()
        self._calls = snapshot.calls
        self._view = snapshot.view
        self._models = snapshot.models
        self._news = 0  # the task that ended or asks
        self._setup: Setup | None = None
        self._windows: LiveWindows | None = None
        self._unseen = False  # it cannot be drawn here: only its voice is left
        self._tell = QTimer(self, interval=_TELL_MS, singleShot=True)
        self._tell.timeout.connect(self._tell_news)
        self._posted.connect(self._follow, Qt.ConnectionType.QueuedConnection)
        self._leave: Callable[[], None] | None = service.subscribe(self._posted.emit)

    # --- what the app asks --------------------------------------------------------------------------

    def show(self) -> bool:
        """Only to see it: the microphone stays as it is. False: it cannot be seen."""
        return self._present()

    def talk(self) -> None:
        """It comes to the front and listens. The first time, they meet."""
        if self._leave is None:
            return
        seen = self._present()
        if (self._settings().welcomed or not seen) and not self._service.snapshot().view.open:
            self._service.talk()

    def settings(self, page: str = "companion") -> bool:
        return self._present(page=page)

    def retranslate(self) -> None:
        if self._windows is not None:
            self._windows.retranslate()

    def stop(self) -> None:
        if self._leave is None:
            return
        self._leave()
        self._leave = None
        self._tell.stop()
        if self._windows is not None:
            self._windows.release()
        if self._setup is not None:
            self._setup.detach()

    # --- the service --------------------------------------------------------------------------------

    @Slot(object)
    def _follow(self, snapshot: LiveSnapshot) -> None:
        if self._leave is None:
            return  # stopped meanwhile
        before, self._view = self._view, snapshot.view
        models, self._models = self._models, snapshot.models
        if snapshot.calls > self._calls:
            self._calls = snapshot.calls
            self._present(focus=False)
        elif before.phase != "asleep" == self._view.phase and self._settings().look == "floating":
            if self._settings().welcomed:
                self._try(lambda windows: windows.wait())
        if _arrived(models, self._models) and self._settings().welcomed and not self._looking():
            title = _("{name} is ready to talk").format(name=snapshot.name)
            words = _("My voice and my hearing are here. Shall we talk?")
            self._say_it(words, Notification("info", title, words, "show_live"))
        if news := _news(before, self._view):
            self._news = news
            self._tell.start()

    def _tell_news(self) -> None:
        """Out loud it is told by the conversation, when it is open."""
        task = next((task for task in self._view.tasks if task.id == self._news), None)
        if task is None or self._looking() or self._view.open:
            return
        told = _notification(self._service.snapshot().name, task)
        if told is not None:
            self._say_it(*told)

    def _looking(self) -> bool:
        return self._windows is not None and self._windows.active

    def _say_it(self, words: str, notification: Notification) -> None:
        """The fox comes up to tell it, or Windows does."""
        if self._shell.settings().notify_level in ("errors", "none"):
            return
        if self._settings().look != "floating" or not self._try(lambda windows: windows.tell(words)):
            self._notify(notification)

    # --- the windows --------------------------------------------------------------------------------

    def _settings(self) -> LiveSettings:
        return self._shell.settings().live

    def _open(self) -> LiveWindows:
        if self._windows is None:
            from app.companion.ui.live.setup import Setup
            from app.companion.ui.live.window import LiveWindows

            self._setup = Setup(self._shell, self._service, parent=self)
            self._windows = LiveWindows(
                self._service,
                self._setup,
                self._remedy,
                self._cannot_be_drawn,
                placement=paths.live_dir() / "window.json",
                parent=self,
            )
        return self._windows

    def _present(self, *, focus: bool = True, page: str = "") -> bool:
        if self._leave is None:
            return False
        self._try(lambda windows: windows.present(focus=focus, page=page))
        return not self._unseen

    def _try(self, act: Callable[[LiveWindows], object]) -> object:
        """What `act` gives; None when there are no windows on this computer."""
        if self._unseen:
            return None
        try:
            return act(self._open())
        except (ImportError, RuntimeError):
            log.exception("the window of the conversation did not open")
            self._cannot_be_drawn()
            return None

    def _cannot_be_drawn(self) -> None:
        """No graphics that Qt Quick can use, or an installation with a file missing."""
        if self._unseen:
            return
        self._unseen = True
        if self._windows is not None:
            self._windows.release()
        name = self._service.snapshot().name
        title = _("{name} cannot appear on this computer").format(name=name)
        self._notify(
            Notification("warning", title, _("The log says why. Only the voice works: we can still talk."), "open_logs")
        )

    def _remedy(self, what: labels.Remedy) -> None:
        if what in _SETTINGS:
            self.settings(_SETTINGS[what])
        elif what == "models":
            self._service.install_models()
        elif what == "logs":
            self._shell.controller.open_logs()
        elif sys.platform == "win32" and (page := _WINDOWS_SETTINGS.get(what)):
            os.startfile(page)


def _arrived(before: LiveModels, now: LiveModels) -> bool:
    """The download has just ended, and nothing is missing."""
    return before.progress is not None and bool(now.packs) and not now.missing


def _news(before: LiveView, now: LiveView) -> int:
    """The task that has just asked for something or ended; 0 when none did."""
    known = {task.id: task for task in before.tasks}
    news = 0
    for task in now.tasks:
        was = known.get(task.id)
        asked = task.ask is not None and (was is None or was.ask != task.ask)
        ended = task.state in ("done", "failed") and was is not None and was.state == "working"
        if asked or ended:
            news = task.id
    return news


def _notification(name: str, task: LiveTask) -> tuple[str, Notification] | None:
    """What the fox says, and the same for Windows to show."""
    request = texts.shorten(task.request, 90)
    if task.ask is not None:  # the fox shows the question itself
        title = _("{name} needs your permission").format(name=name)
        return "", Notification("warning", title, texts.shorten(task.ask.what, 200), "show_live")
    message = f"{request}\n{texts.shorten(task.result, 160)}".strip()
    if task.state == "done":
        title = _("{name} finished a task").format(name=name)
        return _("I finished: {task}").format(task=request), Notification("info", title, message, "show_live")
    if task.state == "failed":
        title = _("{name} could not finish a task").format(name=name)
        words = _("I could not finish: {task}").format(task=request)
        return words, Notification("warning", title, message, "show_live")
    return None


__all__ = ["LiveHost"]
