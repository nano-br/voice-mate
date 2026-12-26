"""Another language for the interface: every window and the tray change at once, where they are.

The `ui` fixture goes on in English, reads "auto" as English, and writes the languages it was asked
for in `spoken`. `speak_marked` puts every text between brackets, so what was not read again shows.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import replace

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtGui import QAction  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QAbstractButton,
    QApplication,
    QGroupBox,
    QLabel,
    QMenu,
    QTabWidget,
    QWidget,
)

from app.companion.contract import CompanionSettings, Notification, UiLanguage  # noqa: E402
from app.companion.ui.app import CompanionUi  # noqa: E402
from app.companion.ui.demo_controller import FakeController  # noqa: E402
from app.companion.ui.dictation_bar import DictationStrip  # noqa: E402
from app.companion.ui.settings_window import SettingsDialog  # noqa: E402
from app.companion.ui.status_window import StatusWindow  # noqa: E402
from app.i18n import catalog_for, set_language  # noqa: E402

Events = Callable[..., bool]


def _save(ui: CompanionUi, fake: FakeController, language: UiLanguage, process_events: Events) -> None:
    """Saved somewhere else than in the settings window."""
    fake.set_settings(replace(fake.settings(), language=language))
    ui.settings_changed()
    process_events()


def _open(ui: CompanionUi) -> SettingsDialog:
    ui.show_settings()
    assert ui.settings_dialog is not None
    return ui.settings_dialog


def _choose(dialog: SettingsDialog, language: UiLanguage) -> None:
    combo = dialog.general_page.language
    index = combo.findData(language)
    assert index >= 0, language
    combo.setCurrentIndex(index)


def _words(window: QWidget) -> list[str]:
    """What is written in a window: its title, labels, buttons, groups and tabs."""
    found = [window.windowTitle()]
    found += [label.text() for label in window.findChildren(QLabel)]
    found += [button.text() for button in window.findChildren(QAbstractButton)]
    found += [group.title() for group in window.findChildren(QGroupBox)]
    for tabs in window.findChildren(QTabWidget):
        found += [tabs.tabText(k) for k in range(tabs.count())]
    return found


def _menu_words(actions: list[QAction]) -> list[str]:
    found = list[str]()
    for action in actions:
        found.append(action.text())
        inner = action.menu()
        if isinstance(inner, QMenu):
            found += _menu_words(inner.actions())
    return [text for text in found if text]


@pytest.fixture
def marked(
    qapp: QApplication, fake: FakeController, speak_marked: Callable[..., None], process_events: Events
) -> Iterator[CompanionUi]:
    """It really speaks another language: "es" puts every text between brackets."""
    ui = CompanionUi(
        fake, tray_available=True, exit_app=lambda: None, speak=speak_marked, language_catalog=lambda name: name
    )
    ui.bridge.attach()
    fake.start()
    process_events()
    yield ui
    ui.quit_app()
    process_events()


def test_saving_a_language_in_the_settings_speaks_it(
    ui: CompanionUi, fake: FakeController, spoken: list[str], process_events: Events
) -> None:
    dialog = _open(ui)
    dialog.tabs.setCurrentWidget(dialog.general_page)
    _choose(dialog, "es")
    dialog.apply_button.click()
    assert process_events(lambda: ui.settings_dialog is not dialog)
    assert spoken == ["es"] and fake.settings().language == "es"
    again = ui.settings_dialog
    assert again is not None and again.isVisible() and not again.is_dirty()
    assert again.tabs.currentWidget() is again.general_page
    assert again.general_page.language.currentData() == "es"
    assert not ui.quitting


def test_ok_closes_the_settings_and_the_next_ones_are_new(
    ui: CompanionUi, spoken: list[str], process_events: Events
) -> None:
    dialog = _open(ui)
    _choose(dialog, "pt-BR")
    dialog.ok_button.click()
    assert process_events(lambda: ui.settings_dialog is None)
    assert spoken == ["pt-BR"]
    assert _open(ui) is not dialog


@pytest.mark.parametrize("language", ["en", "auto"])
def test_the_same_words_change_nothing(
    ui: CompanionUi, fake: FakeController, spoken: list[str], process_events: Events, language: UiLanguage
) -> None:
    """The language of Windows and the same one by its name."""
    assert ui.tray is not None
    before = (ui.status_window, ui.tray.menu)
    _save(ui, fake, "en" if language == "auto" else "auto", process_events)
    _save(ui, fake, language, process_events)
    assert spoken == []
    assert (ui.status_window, ui.tray.menu) == before


def test_another_change_of_the_settings_speaks_nothing(
    ui: CompanionUi, fake: FakeController, spoken: list[str], process_events: Events
) -> None:
    fake.set_settings(replace(fake.settings(), cues_enabled=False))
    ui.settings_changed()
    process_events()
    assert spoken == []


def test_a_language_saved_without_a_window_is_spoken_too(
    ui: CompanionUi, fake: FakeController, spoken: list[str], process_events: Events
) -> None:
    """The assistant changes the settings when it is asked to: only a snapshot tells."""
    fake.set_settings(replace(fake.settings(), language="ru"))
    fake.publish(language="ru")
    assert process_events(lambda: spoken == ["ru"])


def test_settings_that_are_still_being_saved_change_when_they_have_their_answer(
    ui: CompanionUi, fake: FakeController, process_events: Events
) -> None:
    dialog = _open(ui)
    dialog._busy = True
    _save(ui, fake, "es", process_events)
    process_events(lambda: False, 0.25)
    assert ui.settings_dialog is dialog
    dialog._busy = False
    assert process_events(lambda: ui.settings_dialog is not dialog)
    assert ui.settings_dialog is not None and ui.settings_dialog.isVisible()


def test_the_tray_and_every_window_read_their_words_again(
    marked: CompanionUi, fake: FakeController, process_events: Events
) -> None:
    fake.set_settings(replace(fake.settings(), assistant=replace(fake.settings().assistant, mode="own_session")))
    marked.settings_changed()
    marked.show_status()
    marked.show_assistant()
    marked.show_login_help()
    _open(marked)
    process_events()
    tray = marked.tray
    assert tray is not None
    icon = tray.tray
    _save(marked, fake, "es", process_events)

    # Built from nothing in that language, everything says the same.
    fresh = CompanionUi(fake, tray_available=True, exit_app=lambda: None, speak=lambda _language: None)
    for show in (fresh.show_status, fresh.show_assistant, fresh.show_login_help, fresh.show_settings):
        show()
    process_events()
    for name in ("status_window", "assistant_window", "login_dialog", "settings_dialog"):
        window, new = getattr(marked, name), getattr(fresh, name)
        assert window.isVisible(), name
        assert _words(window) == _words(new), name
        assert any(re.search(r"\[\w", text) for text in _words(window)), name
    assert fresh.tray is not None
    assert _menu_words(tray.menu.actions()) == _menu_words(fresh.tray.menu.actions())
    assert "[Settings...]" in _menu_words(tray.menu.actions())
    assert tray.tray is icon and icon.contextMenu() is tray.menu
    fresh.quit_app()


def test_the_strip_of_the_dictation_changes_its_name(
    marked: CompanionUi, fake: FakeController, process_events: Events
) -> None:
    """Nobody sees it: a screen reader says it."""
    strip = marked.dictation_bar.strip = DictationStrip()
    assert strip.windowTitle() == "Dictation"
    _save(marked, fake, "es", process_events)
    assert marked.dictation_bar.strip is strip and strip.windowTitle() == "[Dictation]"


def test_the_new_windows_stand_where_the_old_ones_did(
    ui: CompanionUi, fake: FakeController, process_events: Events
) -> None:
    ui.show_status()
    ui.show_assistant()
    process_events()
    status, assistant = ui.status_window, ui.assistant_window
    assert assistant is not None
    status.setGeometry(40, 50, 640, 600)
    assistant.input.setPlainText("still writing")
    assistant.hide()
    process_events()
    place = status.geometry()
    _save(ui, fake, "es", process_events)
    assert ui.status_window is not status and ui.assistant_window is not assistant
    own = [w for w in QApplication.topLevelWidgets() if isinstance(w, StatusWindow) and w._shell is ui]
    assert [window for window in own if window.isVisible()] == [ui.status_window]
    assert ui.status_window.geometry() == place
    assert ui.assistant_window is not None and not ui.assistant_window.isVisible()
    assert ui.assistant_window.input.toPlainText() == "still writing"
    ui.assistant_window.hide()


def test_a_minimized_window_stays_minimized(ui: CompanionUi, fake: FakeController, process_events: Events) -> None:
    ui.show_status()
    ui.status_window.showMinimized()
    process_events()
    _save(ui, fake, "es", process_events)
    assert ui.status_window.isMinimized()


def test_a_window_never_seen_does_not_appear(ui: CompanionUi, fake: FakeController, process_events: Events) -> None:
    _save(ui, fake, "es", process_events)
    assert not ui.status_window.isVisible()
    assert (ui.settings_dialog, ui.assistant_window, ui.login_dialog) == (None, None, None)


def test_what_was_being_changed_in_the_settings_is_not_lost(
    ui: CompanionUi, fake: FakeController, process_events: Events
) -> None:
    """They are open with an edit, and the language changes beside them."""
    dialog = _open(ui)
    dialog.sounds_page.cues_enabled.click()
    assert dialog.is_dirty()
    _save(ui, fake, "es", process_events)
    assert ui.settings_dialog is dialog and dialog.isVisible() and dialog.is_dirty()
    dialog.cancel_button.click()
    assert process_events(lambda: ui.settings_dialog is None)


def test_without_a_tray_the_main_window_changes_and_nothing_quits(
    qapp: QApplication, fake: FakeController, exits: list[int], process_events: Events
) -> None:
    ui = CompanionUi(
        fake,
        tray_available=False,
        exit_app=lambda: exits.append(0),
        speak=lambda _language: None,
        language_catalog=lambda name: name,
    )
    ui.start(show_window=True)
    fake.start()
    process_events()
    window = ui.status_window
    window.move(QPoint(30, 30))
    _save(ui, fake, "es", process_events)
    assert ui.status_window is not window and ui.status_window.isVisible()
    assert not ui.quitting and exits == []
    ui.notifications.present(Notification("info", "News", "They show in the new window"))
    assert not ui.status_window.message_banner.isHidden()
    ui.quit_app()
    process_events(lambda: exits == [0])


def test_the_jump_list_is_written_again(qapp: QApplication, process_events: Events) -> None:
    written: list[str] = []
    fake = FakeController(settings=CompanionSettings(language="en"))
    ui = CompanionUi(
        fake,
        tray_available=False,
        exit_app=lambda: None,
        update_jump_list=lambda settings: written.append(settings.language),
        speak=lambda _language: None,
        language_catalog=lambda name: name,
    )
    ui.start(show_window=False)
    _save(ui, fake, "zh-CN", process_events)
    assert written == ["en", "zh-CN"]
    ui.status_window.hide()
    ui.bridge.detach()


def test_nothing_is_built_while_quitting(
    ui: CompanionUi, fake: FakeController, spoken: list[str], process_events: Events
) -> None:
    window = ui.status_window
    ui.quit_app()
    _save(ui, fake, "es", process_events)
    assert spoken == [] and ui.status_window is window


def test_by_itself_it_uses_the_real_catalogs(qapp: QApplication, fake: FakeController) -> None:
    ui = CompanionUi(fake, tray_available=False)
    assert ui._speak is set_language
    assert ui._language_catalog is catalog_for  # tested together in tests/test_i18n.py
    ui.bridge.detach()
    ui.deleteLater()
