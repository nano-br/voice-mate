"""What the views (tray, status window, settings window) may ask of the app shell."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from app.companion.contract import CompanionController, CompanionSettings, RecentItem
from app.companion.ui.bridge import ControllerBridge
from app.protocol.models import SttMode


class Shell(Protocol):
    """Implemented by `CompanionUi` (ui/app.py); the views never talk to each other directly."""

    @property
    def controller(self) -> CompanionController: ...

    @property
    def bridge(self) -> ControllerBridge: ...

    @property
    def has_tray(self) -> bool: ...

    @property
    def quitting(self) -> bool:
        """Quit has started: no window may pop up any more."""

    def settings(self) -> CompanionSettings:
        """`controller.settings()`, read live every time: the UI never keeps a copy."""

    def settings_changed(self) -> None:
        """Settings were applied: re-render what depends on them."""

    def opens_live(self) -> bool:
        """VoiceMate opens with the companion, and not with the status window: with the light engine,
        and, for whoever used VoiceMate before, once they have met."""

    def show_main(self) -> None:
        """What "Open VoiceMate" opens: the live conversation or the status window."""

    def show_status(self) -> None: ...

    def show_settings(self) -> None: ...

    def show_assistant(self) -> None: ...

    def show_live(self) -> None:
        """The live conversation, without opening the microphone."""

    def talk_live(self) -> None:
        """The live conversation comes to the front and listens."""

    def show_live_settings(self) -> None:
        """The settings of the live conversation, beside it."""

    def show_login_help(self) -> None:
        """Explain how to sign in to Claude again (the assistant's login expired)."""

    def confirm_wsl_restart(self) -> None:
        """Answer the controller's pending question (policy "ask")."""

    def confirm_restart_wsl(self) -> None:
        """A manual "Restart WSL" (menu, jump list): confirm first, it stops every distro."""

    def set_muted(self, muted: bool) -> None: ...

    def copy_result(self, item: RecentItem) -> None: ...

    def confirm_clear_pending(self) -> None:
        """Ask before emptying the Not copied list: its texts cannot be copied afterwards."""

    def quit_app(self) -> None: ...

    def switch_stt_mode(self, mode: SttMode) -> None:
        """Switch where the engine transcribes, installing the mode first when needed (asks)."""

    def ensure_stt_ready(self, settings: CompanionSettings, on_result: Callable[[bool], None]) -> None:
        """Before applying `settings`: install their transcription mode if missing (asks first).
        `on_result(True)` once it is safe to apply them, False when the user said no or it failed."""
