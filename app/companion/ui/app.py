"""`CompanionUi`: wires the controller to the tray, the status window, the settings window
and the notifications, and owns the app-level flows (commands, quit, restart)."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from typing import Final, get_args

from PySide6.QtCore import QCoreApplication, QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QAbstractButton, QMessageBox, QSystemTrayIcon, QWidget

from app.companion.assistant.contract import AssistantSnapshot
from app.companion.assistant.own_session import find_cli
from app.companion.contract import (
    CompanionCommand,
    CompanionController,
    CompanionSettings,
    CompanionSnapshot,
    Notification,
    RecentItem,
    UiLanguage,
)
from app.companion.ui import texts
from app.companion.ui.assistant_window import AssistantWindow
from app.companion.ui.bridge import ControllerBridge
from app.companion.ui.chords import display_chord
from app.companion.ui.dictation_bar import DictationBar
from app.companion.ui.icons import app_icon
from app.companion.ui.live.host import LiveHost
from app.companion.ui.login_dialog import LoginHelpDialog
from app.companion.ui.notifications import NotificationPresenter
from app.companion.ui.settings_window import SettingsDialog
from app.companion.ui.status_window import StatusWindow
from app.companion.ui.stt_install import SttInstallDialog, mode_title
from app.companion.ui.tray import TrayIcon
from app.companion.ui.view_model import chord_for, displayed_flows
from app.i18n import _, catalog_for, set_language
from app.protocol.models import SttCheckReport, SttDevice, SttMode

log = logging.getLogger(__name__)

# The controller calls on_done within 15 s; past this, quit anyway.
QUIT_SAFETY_MS: Final = 20_000
# Logoff/shutdown (aboutToQuit without our Quit): how long to wait for a clean stop.
SESSION_END_WAIT_S: Final = 8.0
CLOCK_MS: Final = 1000
# Linux autostart: the panel's tray may appear after us; wait this long before
# falling back to the window.
TRAY_WAIT_S: Final = 15.0
TRAY_POLL_MS: Final = 500
SAVING_POLL_MS: Final = 100  # until the settings window has its answer
COMMANDS: Final[tuple[CompanionCommand, ...]] = get_args(CompanionCommand)

# Reads the applied settings to rebuild the taskbar jump list (main.py passes it on Windows).
JumpListUpdater = Callable[[CompanionSettings], None]
# Puts the process in a language (main.py, `language_speaker`).
Speak = Callable[[UiLanguage], None]
# The catalog a language setting selects (`app.i18n.catalog_for`).
LanguageCatalog = Callable[[UiLanguage], str]


class CompanionUi(QObject):
    """Implements `Shell` for the views."""

    quit_started = Signal()
    quit_finished = Signal()

    def __init__(
        self,
        controller: CompanionController,
        *,
        tray_available: bool | None = None,
        tray_probe: Callable[[], bool] = QSystemTrayIcon.isSystemTrayAvailable,
        exit_app: Callable[[], None] = QCoreApplication.quit,
        update_jump_list: JumpListUpdater | None = None,
        speak: Speak = set_language,
        language_catalog: LanguageCatalog = catalog_for,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._controller = controller
        self._exit_app = exit_app
        self._tray_probe = tray_probe
        self._update_jump_list = update_jump_list
        self._speak = speak
        self._language_catalog = language_catalog
        self._language = controller.settings().language  # the one in use (main.py spoke it before the UI)
        self._bridge = ControllerBridge(controller, self)
        self._quitting = False
        self._quit_done = False
        self._wsl_box: QMessageBox | None = None
        self._restart_wsl_box: QMessageBox | None = None
        self._clear_pending_box: QMessageBox | None = None
        self._stt_box: QMessageBox | None = None
        self._stt_dialog: SttInstallDialog | None = None
        self._stt_busy = False  # a transcription mode check, question or install is under way
        self._jump_list_mode: str | None = None

        self.tray: TrayIcon | None = None
        self.status_window = StatusWindow(self)
        self.settings_dialog: SettingsDialog | None = None
        self.assistant_window: AssistantWindow | None = None
        self.login_dialog: LoginHelpDialog | None = None
        live = controller.live()
        self.live = LiveHost(self, live, self._present_notification, self) if live is not None else None
        self.dictation_bar = DictationBar(live, lambda: self.settings().dictation_bar, self._chord_of, self)
        self.notifications = NotificationPresenter(
            None,
            self.status_window,
            {
                "show_status": self.show_status,
                "open_logs": controller.open_logs,
                "open_settings": self.show_settings,
                "show_login_help": self.show_login_help,
                "show_live": self.show_live,
            },
            self,
        )
        if tray_available if tray_available is not None else tray_probe():
            self._create_tray()
        self._bridge.snapshot_changed.connect(self._render)
        self._bridge.notification_received.connect(self._present_notification)
        self._clock = QTimer(self)
        self._clock.setInterval(CLOCK_MS)
        self._clock.timeout.connect(self._tick)
        self._tray_wait = QTimer(self)
        self._tray_wait.setInterval(TRAY_POLL_MS)
        self._tray_wait.timeout.connect(self._poll_tray)
        self._tray_wait_deadline = 0.0
        # The assistant's window hotkey: each new request presents the window.
        assistant = controller.assistant()
        self._window_requests = assistant.snapshot().window_requests
        self._login_notified = assistant.snapshot().login_expired
        self._unsubscribe_assistant = assistant.subscribe(
            lambda snapshot: self._bridge.call_soon(lambda: self._assistant_changed(snapshot))
        )

    # ------------------------------------------------------------------ Shell

    @property
    def controller(self) -> CompanionController:
        return self._controller

    @property
    def bridge(self) -> ControllerBridge:
        return self._bridge

    @property
    def has_tray(self) -> bool:
        return self.tray is not None

    @property
    def quitting(self) -> bool:
        return self._quitting

    def settings(self) -> CompanionSettings:
        # Never cached: the core also changes settings (client_key, a detected engine_dir).
        return self._controller.settings()

    def settings_changed(self) -> None:
        self._follow_language()
        self._render(self._bridge.snapshot)
        self._refresh_jump_list()

    def opens_live(self) -> bool:
        settings = self.settings()
        return self.live is not None and (settings.engine_mode == "light" or settings.live.welcomed)

    def show_main(self) -> None:
        if self._quitting:
            return
        if self.live is None or not self.opens_live() or not self.live.show():
            self.show_status()

    def show_status(self) -> None:
        if not self._quitting:
            self.status_window.present()

    def show_settings(self) -> None:
        if self._quitting:
            return
        if self.settings_dialog is None:
            self.settings_dialog = SettingsDialog(self)
            self.settings_dialog.present(reload=False)
            return
        self.settings_dialog.present(reload=not self.settings_dialog.isVisible())

    def _assistant_changed(self, snapshot: AssistantSnapshot) -> None:
        if snapshot.window_requests > self._window_requests:
            self._window_requests = snapshot.window_requests
            self.show_assistant()
        # The Claude sign-in expired: one notification per occurrence (it ends when a turn works again).
        if snapshot.login_expired and not self._login_notified:
            self._present_notification(
                Notification(
                    "warning",
                    _("Sign in to Claude again"),
                    _("The assistant cannot answer until you renew its Claude sign-in. Click here to see how."),
                    "show_login_help",
                )
            )
        self._login_notified = snapshot.login_expired

    def show_assistant(self) -> None:
        if self._quitting:
            return
        if self.assistant_window is None:
            self.assistant_window = AssistantWindow(self)
        self.assistant_window.present()

    def show_live(self) -> None:
        if self.live is not None and not self._quitting:
            self.live.show()

    def talk_live(self) -> None:
        if self.live is not None and not self._quitting:
            self.live.talk()

    def show_live_settings(self) -> None:
        if self.live is not None and not self._quitting:
            self.live.settings()

    def show_login_help(self) -> None:
        if self._quitting:
            return
        cli = find_cli()  # read each time: it may have been installed since
        if self.login_dialog is None:
            self.login_dialog = LoginHelpDialog(cli)
        self.login_dialog.present(cli)

    def confirm_wsl_restart(self) -> None:
        if self._wsl_box is not None:
            self._wsl_box.raise_()
            self._wsl_box.activateWindow()
            return
        box, restart = _question(
            _("Restart WSL now?"),
            _("WSL audio is not working. Restarting WSL fixes it, but it also stops every running distro."),
            _("Restart WSL"),
            _("Not now"),
        )
        box.finished.connect(lambda _result: self._on_wsl_answer(box, box.clickedButton() is restart))
        self._wsl_box = box
        box.show()

    def _on_wsl_answer(self, box: QMessageBox, approved: bool) -> None:
        answered = self._wsl_box
        if answered is None or answered is not box:
            return  # closed by the app (the question went away), not answered
        self._wsl_box = None
        answered.deleteLater()
        self._controller.answer_wsl_restart(approved)

    def confirm_restart_wsl(self) -> None:
        if self._quitting or self.settings().engine_mode != "wsl2":
            log.info("Restart WSL ignored: not in WSL mode")
            return
        if self._restart_wsl_box is not None:
            self._restart_wsl_box.raise_()
            self._restart_wsl_box.activateWindow()
            return
        box, restart = _question(
            _("Restart WSL?"),
            _("This stops every running WSL distro, Docker included, and starts the engine again."),
            _("Restart WSL"),
            _("Cancel"),
        )

        def answered(_result: int) -> None:
            self._restart_wsl_box = None
            box.deleteLater()
            if box.clickedButton() is restart and not self._quitting:
                self._controller.restart_wsl()

        box.finished.connect(answered)
        self._restart_wsl_box = box
        box.show()

    def set_muted(self, muted: bool) -> None:
        controller = self._controller

        def apply() -> list[str]:
            # Read the live settings in the worker: only cues_enabled changes.
            return controller.apply_settings(replace(controller.settings(), cues_enabled=not muted))

        self._bridge.run_async(apply, self._mute_applied, lambda exc: self._mute_applied([str(exc)]))

    def _mute_applied(self, errors: list[str]) -> None:
        if errors:
            self._present_notification(Notification("error", _("Could not change the sounds"), errors[0]))
        self.settings_changed()  # the menu check follows what was actually applied

    def copy_result(self, item: RecentItem) -> None:
        self._controller.copy_result(item.instance, item.record["result_seq"])

    def confirm_clear_pending(self) -> None:
        if self._quitting:
            return
        if self._clear_pending_box is not None:
            self._clear_pending_box.raise_()
            self._clear_pending_box.activateWindow()
            return
        # What the user sees now: an item that fails meanwhile is not cleared unseen.
        keys = tuple((item.instance, item.record["result_seq"]) for item in self._controller.pending_results())
        box, clear = _question(
            _('Clear the "Not copied" list?'),
            _("These transcriptions never reached the clipboard. Once cleared, they cannot be copied any more."),
            _("Clear list"),
            _("Cancel"),
        )

        def answered(_result: int) -> None:
            self._clear_pending_box = None
            box.deleteLater()
            if box.clickedButton() is clear and not self._quitting:
                self._controller.clear_pending(keys)

        box.finished.connect(answered)
        self._clear_pending_box = box
        box.show()

    def switch_stt_mode(self, mode: SttMode) -> None:
        """Tray menu: make sure the mode is installed (asking first), then switch to it."""
        if self._quitting or mode == self.settings().stt_mode:
            return
        controller = self._controller

        def switch(ready: bool) -> None:
            if not ready or self._quitting:
                self.settings_changed()  # the menu check goes back to the mode in use
                return

            def apply() -> list[str]:
                return controller.apply_settings(replace(controller.settings(), stt_mode=mode))

            self._bridge.run_async(apply, self._stt_applied, lambda exc: self._stt_applied([str(exc)]))

        self.ensure_stt_ready(replace(self.settings(), stt_mode=mode), switch)

    def _stt_applied(self, errors: list[str]) -> None:
        if errors:
            self._present_notification(Notification("error", _("Could not change the transcription mode"), errors[0]))
        self.settings_changed()

    def ensure_stt_ready(self, settings: CompanionSettings, on_result: Callable[[bool], None]) -> None:
        """Before `settings` are applied: is their transcription mode installed? If not, ask
        and install it. `on_result(True)` = go ahead and apply. When the check cannot tell
        (WSL down, no engine folder), go ahead: the engine falls back to the CPU and says so."""
        if settings.stt_mode == "auto" or settings.engine_mode in ("external", "light"):
            on_result(True)
            return
        if self._stt_busy:
            pending = self._stt_dialog or self._stt_box
            if pending is not None:
                pending.raise_()
                pending.activateWindow()
            self._present_notification(
                Notification(
                    "info",
                    _("Transcription mode change under way"),
                    _("Wait for the current change to finish, then try again."),
                )
            )
            on_result(False)
            return
        self._stt_busy = True
        controller = self._controller

        def done(ready: bool) -> None:
            self._stt_busy = False
            on_result(ready)

        self._bridge.run_async(
            lambda: controller.check_stt(settings),
            lambda report: self._stt_checked(settings, report, done),
            lambda _exc: self._stt_checked(settings, None, done),
        )

    def _stt_checked(
        self, settings: CompanionSettings, report: SttCheckReport | None, done: Callable[[bool], None]
    ) -> None:
        mode: SttDevice = "gpu" if settings.stt_mode == "gpu" else "cpu"
        if self._quitting:
            done(False)
            return
        if report is None:
            log.warning("could not check the %s mode; switching anyway", mode)
            done(True)
            return
        status = report["gpu"] if mode == "gpu" else report["cpu"]
        if status["ready"]:
            done(True)
            return
        if not status["supported"]:
            self._present_notification(
                Notification(
                    "error",
                    _("No GPU mode on this computer"),
                    _("VoiceMate found no graphics card it can use. The CPU mode keeps working."),
                )
            )
            done(False)
            return
        box, install = _question(
            _("Install the {mode}?").format(mode=mode_title(mode)),
            _(
                "The {mode} is not installed yet. VoiceMate will download {size} and install it only inside "
                "its own engine environment (nothing else on the computer changes). This can take several "
                "minutes. Install now?"
            ).format(mode=mode_title(mode), size=texts.download_size(status["download_mb"])),
            _("Install"),
            _("Cancel"),
        )

        def answered(_result: int) -> None:
            current = self._stt_box
            if current is None or current is not box:
                done(False)  # closed by quit, not answered
                return
            self._stt_box = None
            current.deleteLater()
            if current.clickedButton() is not install or self._quitting:
                done(False)
                return
            dialog = SttInstallDialog(self, settings, mode, lambda ok: self._stt_installed(ok, done))
            # The dialog has no parent: this reference keeps it (and the install log it shows
            # after a failure) alive until the user closes it.
            dialog.finished.connect(lambda _result: self._stt_dialog_closed(dialog))
            self._stt_dialog = dialog
            dialog.start()

        box.finished.connect(answered)
        self._stt_box = box
        box.show()
        box.raise_()
        box.activateWindow()

    def _stt_installed(self, ok: bool, done: Callable[[bool], None]) -> None:
        done(ok and not self._quitting)

    def _stt_dialog_closed(self, dialog: SttInstallDialog) -> None:
        if self._stt_dialog is dialog:
            self._stt_dialog = None
        dialog.deleteLater()

    # ------------------------------------------------------------------ lifecycle

    def start(self, show_window: bool, wait_for_tray: bool = False) -> None:
        """Subscribe and show the UI (the caller then starts the controller).

        `wait_for_tray`: started at login without a tray yet (Linux panels load after us):
        poll for it before falling back to the window.
        """
        self._bridge.attach()
        self._refresh_jump_list()
        if self.tray is not None:
            self.tray.show()
            if show_window:
                self.show_main()
            return
        if wait_for_tray and not show_window:
            self._tray_wait_deadline = time.monotonic() + TRAY_WAIT_S
            self._tray_wait.start()
            return
        self.status_window.present()

    def _poll_tray(self) -> None:
        if self._quitting:
            self._tray_wait.stop()
            return
        if self._tray_probe():
            self._tray_wait.stop()
            self._create_tray()
            if self.tray is not None:
                self.tray.show()
            return
        if time.monotonic() >= self._tray_wait_deadline:
            self._tray_wait.stop()
            log.info("no system tray after %.0f s: the status window is the main window", TRAY_WAIT_S)
            self.status_window.present()

    def _create_tray(self) -> None:
        if self.tray is not None:
            return
        self.tray = TrayIcon(self, self)
        self.notifications.set_tray(self.tray)

    def handle_command(self, command: CompanionCommand) -> None:
        """A command forwarded by a second launch (jump list, pinned shortcut)."""
        if command not in COMMANDS:
            log.warning("unknown command ignored: %r", command)
            return
        if self._quitting:
            log.info("command %s ignored: quitting", command)
            return
        log.info("command from another launch: %s", command)
        if command == "show":
            self.show_main()
        elif command == "settings":
            self.show_settings()
        elif command == "quit":
            self.quit_app()
        elif command == "restart-engine":
            self._controller.restart_engine()
        elif command == "restart-wsl":
            self.confirm_restart_wsl()

    def quit_app(self) -> None:
        """Quit VoiceMate: the controller stops what it started, then the Qt loop ends."""
        if self._quitting:
            return
        self._quitting = True
        log.info("quitting")
        # Safety net first: even if quit() never calls back (or raises), the app ends.
        QTimer.singleShot(QUIT_SAFETY_MS, self._finish_quit)
        self.quit_started.emit()
        self._tray_wait.stop()
        if self.settings_dialog is not None:
            self.settings_dialog.hotkeys_page.cancel_capture()
            self.settings_dialog.hide()
        for attribute in ("_wsl_box", "_restart_wsl_box", "_clear_pending_box", "_stt_box"):
            box = getattr(self, attribute)
            if box is not None:
                setattr(self, attribute, None)
                box.close()
                box.deleteLater()
        if self._stt_dialog is not None:
            self._stt_dialog.close()  # the install itself runs on: it must not stop half way
        if self.tray is not None:
            self.tray.set_quitting()
        self._unsubscribe_assistant()
        if self.live is not None:
            self.live.stop()
        self.dictation_bar.stop()
        if self.assistant_window is not None:
            self.assistant_window.set_quitting()
        self.status_window.set_quitting()
        try:
            self._controller.quit(lambda: self._bridge.call_soon(self._finish_quit))
        except Exception:
            log.exception("controller.quit failed; quitting at once")
            self._finish_quit()

    def _finish_quit(self) -> None:
        if self._quit_done:
            return
        self._quit_done = True
        self._clock.stop()
        self._bridge.detach()
        if self.tray is not None:
            self.tray.hide()
        self.status_window.hide()
        self.quit_finished.emit()
        # Deferred: a quit buffered during startup can finish before app.exec() runs, and a
        # QCoreApplication.quit() made before the loop starts is silently dropped. A
        # zero-delay timer fires once the loop runs (or at once, if it already does).
        QTimer.singleShot(0, self._exit_app)

    def on_about_to_quit(self) -> None:
        """The Qt loop is ending without our Quit (e.g. the session ends): stop cleanly anyway."""
        if self._quitting:
            return
        self._quitting = True
        self.quit_started.emit()
        if self.live is not None:
            self.live.stop()
        self.dictation_bar.stop()
        done = threading.Event()
        try:
            self._controller.quit(done.set)
        except Exception:
            log.exception("controller.quit failed at session end")
            done.set()
        if not done.wait(SESSION_END_WAIT_S):
            log.warning("controller did not finish quitting in %.0f s", SESSION_END_WAIT_S)
        self._bridge.detach()

    # ------------------------------------------------------------------ another language

    def _follow_language(self) -> None:
        """The interface speaks the chosen language as soon as it is saved, whoever saved it."""
        language, before = self.settings().language, self._language
        if language == before or self._quitting:
            return
        self._language = language
        if self._language_catalog(language) == self._language_catalog(before):
            return
        log.info("the interface speaks another language: %s", language)
        self._speak(language)
        if self.tray is not None:
            self.tray.retranslate()
        if self.live is not None:
            self.live.retranslate()
        self.dictation_bar.retranslate()
        self._jump_list_mode = None
        self._refresh_jump_list()
        # Later: the window that asked for it may still be in the middle of saving.
        QTimer.singleShot(0, self._build_windows_again)

    def _build_windows_again(self) -> None:
        """The older windows keep the words they were built with: new ones take their places."""
        if self._quitting:
            return
        status, self.status_window = self.status_window, StatusWindow(self)
        self.notifications.set_status_window(self.status_window)
        _replace(status, self.status_window)
        if (assistant := self.assistant_window) is not None:
            self.assistant_window = AssistantWindow(self)
            self.assistant_window.input.setPlainText(assistant.input.toPlainText())
            _replace(assistant, self.assistant_window)
            assistant.set_quitting()
        if (login := self.login_dialog) is not None:
            self.login_dialog = LoginHelpDialog(find_cli())
            _replace(login, self.login_dialog)
        self._build_settings_again()

    def _build_settings_again(self) -> None:
        dialog = self.settings_dialog
        if dialog is None or self._quitting:
            return
        if dialog.saving:  # it still waits for the answer to what it saved
            QTimer.singleShot(SAVING_POLL_MS, self._build_settings_again)
        elif not dialog.isVisible():
            self.settings_dialog = None  # the next `show_settings` builds it
            dialog.deleteLater()
        elif dialog.is_dirty():  # nothing that was typed there is lost: when it closes
            dialog.finished.connect(self._build_settings_again, Qt.ConnectionType.SingleShotConnection)
        else:
            dialog.hotkeys_page.cancel_capture()
            self.settings_dialog = SettingsDialog(self)
            self.settings_dialog.tabs.setCurrentIndex(dialog.tabs.currentIndex())
            _replace(dialog, self.settings_dialog)

    # ------------------------------------------------------------------ rendering

    def _present_notification(self, notification: Notification) -> None:
        if self._quitting:
            return
        self.notifications.present(notification)

    def _render(self, snapshot: CompanionSnapshot) -> None:
        if self._quitting:
            return
        self._follow_language()  # it may have been changed without a window: by the assistant, when asked to
        if self.tray is not None:
            self.tray.show_snapshot(snapshot)
        self.status_window.show_snapshot(snapshot)
        self.dictation_bar.show_snapshot(snapshot)
        if self.assistant_window is not None:
            self.assistant_window.show_companion(snapshot)
        if snapshot.tray_state == "recording" and snapshot.recording_since is not None:
            if not self._clock.isActive():
                self._clock.start()
        else:
            self._clock.stop()
        if not snapshot.pending_wsl_restart and self._wsl_box is not None:
            box, self._wsl_box = self._wsl_box, None
            box.close()
            box.deleteLater()

    def _chord_of(self, flow: str | None) -> str:
        """The shortcut of a dictation, as people write it: pressed again, it ends it."""
        snapshot, settings = self._bridge.snapshot, self.settings()
        entry = next((entry for entry in displayed_flows(snapshot, settings) if entry.name == flow), None)
        chord = chord_for(entry, snapshot, settings) if entry is not None else ""
        return display_chord(chord) if chord else ""

    def _tick(self) -> None:
        if self.tray is not None:
            self.tray.refresh_time()
        self.status_window.refresh_time()
        if self.assistant_window is not None:
            self.assistant_window.refresh_time()

    def _refresh_jump_list(self) -> None:
        """The jump list offers Restart WSL only in WSL mode: rebuild it when the mode changes."""
        if self._update_jump_list is None:
            return
        settings = self.settings()
        if settings.engine_mode == self._jump_list_mode:
            return
        self._jump_list_mode = settings.engine_mode
        try:
            self._update_jump_list(settings)
        except Exception:
            log.warning("could not update the jump list", exc_info=True)


def _replace(old: QWidget, new: QWidget) -> None:
    """`new` stands where `old` did, seen if it was seen. The old one is not closed: without a tray that quits."""
    if old.windowHandle() is not None:  # it had a place on the screen
        new.restoreGeometry(old.saveGeometry())
    if old.isMinimized():
        new.showMinimized()
    elif old.isVisible():
        new.show()
        if old.isActiveWindow():
            new.raise_()
            new.activateWindow()
    old.hide()
    old.deleteLater()


def _question(title: str, text: str, accept: str, reject: str) -> tuple[QMessageBox, QAbstractButton]:
    """A question shown with show() (never exec()), with our own (translated) button texts;
    the caller picks the modality. The default (Enter) is `reject`: restarting stops things
    (every WSL distro, the engine) and clearing the Not copied list cannot be undone, so they
    must be an explicit click."""
    box = QMessageBox(QMessageBox.Icon.Question, title, text)
    box.setWindowIcon(app_icon())
    accept_button = box.addButton(accept, QMessageBox.ButtonRole.AcceptRole)
    reject_button = box.addButton(reject, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(reject_button)
    box.setEscapeButton(reject_button)
    return box, accept_button
