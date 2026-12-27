"""What QML calls `setup`: the settings of the live conversation and all that has to be in place for it.

QML reads and writes `setup.values`; what changes is saved a moment later, all at once.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any, Final, Literal

from PySide6.QtCore import Property, QObject, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices
from PySide6.QtQml import QQmlPropertyMap
from PySide6.QtWidgets import QFileDialog

from app.companion import paths
from app.companion.assistant.claude_code import (
    INSTALL_COMMAND,
    ClaudeState,
    ClaudeStatus,
    claude_status,
    install_script,
    open_terminal,
    sign_in_script,
)
from app.companion.assistant.instructions import StandingInstructions
from app.companion.assistant.login import LOGIN_COMMAND
from app.companion.assistant.personality import obsidian_vaults
from app.companion.contract import LIVE_HOTKEY_ACTION, CompanionSettings, HotkeyCheck, LiveSettings
from app.companion.live.contract import LiveService, LiveSnapshot, LiveSound, NameOf, StartedBy
from app.companion.live.memory import Memory, day
from app.companion.live.phrases import default_name
from app.companion.live.voices import voice_of
from app.companion.ui import texts
from app.companion.ui.chords import chord_from_key, display_chord, modifiers_display
from app.companion.ui.live import choices, labels
from app.companion.ui.live.rows import Rows
from app.companion.ui.shell import Shell
from app.companion.ui.view_model import idle_chord
from app.i18n import _, active_language
from app.modelstore.catalog import PACKS, PackId
from app.protocol.live import Level, SpeechEnded, SpeechTrack

log = logging.getLogger(__name__)

SAVE_MS: Final = 250
CLAUDE_MS: Final = 3_000  # while the person installs it or signs in, somewhere else
HEARD_S: Final = 0.5  # of voice: a cough is not enough
_VOICE: Final = 0.6  # from here on the engine is quite sure that it is a voice
_LEVEL_S: Final = 0.05  # between two levels

# What each page of the settings (and each step of the welcome) needs open.
_LISTENS: Final = frozenset({"sound", "microphone", "voice"})
_RECORDS: Final = frozenset({"phrase", "call"})
_ASKS_CLAUDE: Final = frozenset({"conversation", "hello", "claude"})
_LISTS: Final = frozenset({"language", "input_device", "output_device"})  # what other lists depend on
_HEARD_AT_ONCE: Final = frozenset({"voice", "voice_speed", "voice_size", "volume", "output_device"})


def read(settings: CompanionSettings) -> dict[str, object]:
    """The settings that are asked here, by the name QML uses."""
    return {
        **asdict(settings.live),
        "person": settings.assistant.user_name,
        "permission": settings.assistant.permission_mode,
        "interface": settings.language,
        "at_login": settings.start_at_login,
        "dictation_bar": settings.dictation_bar,
        "personality": settings.assistant.personality_source,
        "notes": settings.assistant.obsidian_vault,
    }


def write(settings: CompanionSettings, changes: Mapping[str, object]) -> CompanionSettings:
    now = read(settings)
    new: dict[str, Any] = {key: _like(now[key], value) for key, value in changes.items()}
    assistant = replace(
        settings.assistant,
        user_name=new.pop("person", now["person"]),
        permission_mode=new.pop("permission", now["permission"]),
        personality_source=new.pop("personality", now["personality"]),
        obsidian_vault=new.pop("notes", now["notes"]),
    )
    return replace(
        settings,
        assistant=assistant,
        language=new.pop("interface", now["interface"]),
        start_at_login=new.pop("at_login", now["at_login"]),
        dictation_bar=new.pop("dictation_bar", now["dictation_bar"]),
        live=replace(settings.live, **new),
    )


def _like(before: object, value: object) -> object:
    """QML has a single kind of number."""
    if isinstance(before, bool):
        return bool(value)
    if isinstance(before, (int, float)):
        assert isinstance(value, (int, float))
        return round(value) if isinstance(before, int) else float(value)
    return str(value).strip()


class Setup(QObject):
    changed = Signal()
    listed = Signal()  # what can be chosen is another
    reworded = Signal()  # it is the same, in another language

    _posted = Signal(object)
    _sounded = Signal(object)

    def __init__(
        self,
        shell: Shell,
        service: LiveService,
        *,
        status: Callable[[], ClaudeStatus] = claude_status,
        terminal: Callable[[str], None] = open_terminal,
        browse: Callable[[QUrl], object] = QDesktopServices.openUrl,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._shell = shell
        self._service = service
        self._status = status
        self._terminal = terminal
        self._browse = browse
        self._snapshot = service.snapshot()
        self._page = ""
        self._problem = ""

        # Since Qt 6.11 it is not made with its constructor any more.
        self._values: QQmlPropertyMap = getattr(QQmlPropertyMap, "create", QQmlPropertyMap)(self)
        self._show_values()
        self._values.valueChanged.connect(self._touched)
        self._changes: dict[str, object] = {}
        self._sent: dict[str, object] = {}  # being saved
        self._to_say: NameOf | None = None  # the name the person wants to hear, once it is saved
        self._saving = QTimer(self, interval=SAVE_MS, singleShot=True)
        self._saving.timeout.connect(self.save)

        self._claude: ClaudeStatus | None = None  # not asked yet
        self._asking_claude = False
        self._claude_again = QTimer(self, interval=CLAUDE_MS, singleShot=True)
        self._claude_again.timeout.connect(self._ask_claude)

        self._capturing = False
        self._held = ""  # the modifiers of the shortcut that is being pressed
        self._chord_check: HotkeyCheck = "ok"

        self._hearing: Callable[[], None] | None = None
        self._voiced = 0.0
        self._speaking = False

        self.models = Rows(("name", "purpose", "size", "licence", "link", "here"), self)
        self.phrases = Rows(("name",), self)
        self._posted.connect(self._follow, Qt.ConnectionType.QueuedConnection)
        self._sounded.connect(self._heard, Qt.ConnectionType.QueuedConnection)
        self._leave: Callable[[], None] | None = service.subscribe(self._posted.emit)

    def detach(self) -> None:
        self.visit("")
        self.save()
        self._claude_again.stop()
        if self._leave is not None:
            self._leave()
            self._leave = None

    # --- the settings -------------------------------------------------------------------------------

    @property
    def live(self) -> LiveSettings:
        """As the person chose it, even while it is being saved."""
        return write(self._shell.settings(), self._sent | self._changes).live

    def put(self, **values: object) -> None:
        """As if the person had changed them."""
        for key, value in values.items():
            if self._values.value(key) != value:
                self._values.insert(key, value)
                self._touched(key, value)

    def _show_values(self) -> None:
        for key, value in read(self._shell.settings()).items():
            if self._values.value(key) != value:
                self._values.insert(key, value)

    @Slot(str, object)
    def _touched(self, key: str, value: object) -> None:
        self._changes[key] = value
        self._saving.start()
        if key in _LISTS:
            self.listed.emit()
        self.changed.emit()

    def save(self) -> None:
        self._saving.stop()
        if not self._changes:
            return
        changes, self._changes = self._changes, {}
        self._sent |= changes
        controller, bridge = self._shell.controller, self._shell.bridge

        def apply() -> None:
            errors = controller.apply_settings(write(controller.settings(), changes))
            bridge.call_soon(lambda: self._saved(changes, errors))

        bridge.run_serial(apply)

    def _saved(self, changes: Mapping[str, object], errors: list[str]) -> None:
        self._problem = errors[0] if errors else ""
        self._sent = {key: value for key, value in self._sent.items() if changes.get(key, self) != value}
        if not self._changes and not self._sent:  # nothing else was changed meanwhile
            self._show_values()
        self._shell.settings_changed()
        self._service.apply_settings()
        if self._to_say is not None:
            if not self._sent:  # what was still on its way may be the name
                self._say_name()
        elif not errors and _HEARD_AT_ONCE & changes.keys() and self._closed():
            self._service.try_voice()
        self.changed.emit()

    def _closed(self) -> bool:
        return not self._snapshot.view.open

    # --- what is on the screen ----------------------------------------------------------------------

    def retranslate(self) -> None:
        self.reworded.emit()
        self.listed.emit()
        self._follow(self._snapshot)

    def _rules(self) -> list[str]:
        return [item.text for item in StandingInstructions(paths.assistant_instructions_path()).items()]

    def _remembered(self) -> list[str]:
        talks = Memory(paths.live_memory_path()).talks()
        return [f"{day(talk.started)}  {'; '.join(talk.notes) or talk.said[-80:]}" for talk in reversed(talks)]

    @Slot()
    def forgetTalks(self) -> None:  # noqa: N802 (QML)
        Memory(paths.live_memory_path()).forget()
        self.changed.emit()

    @Slot()
    def chooseNotes(self) -> None:  # noqa: N802 (QML)
        known = obsidian_vaults()
        start = str(self._values.value("notes") or (known[0] if known else ""))
        chosen = QFileDialog.getExistingDirectory(None, _("My notes"), start)
        if chosen:
            self.put(notes=str(Path(chosen)))

    @Slot()
    def editPersonality(self) -> None:  # noqa: N802 (QML)
        self._shell.show_assistant()

    @Slot(str)
    def forgetRule(self, text: str) -> None:  # noqa: N802 (QML)
        StandingInstructions(paths.assistant_instructions_path()).forget(text)
        self.changed.emit()

    @Slot(str)
    def visit(self, page: str) -> None:
        """A page of the settings, a step of the welcome, or "": what it needs opens, the rest closes."""
        before, self._page = self._page, page
        if page == before:
            return
        if not self._changes and not self._sent:  # they may have changed somewhere else
            self._show_values()
        if (page in _LISTENS) != (before in _LISTENS):
            self._listen(page in _LISTENS)
        if before in _RECORDS:
            self._service.cancel_recording()
        if self._capturing:
            self.capture(False)
        self._claude_again.stop()
        if page in _ASKS_CLAUDE:
            self._ask_claude()

    def _listen(self, on: bool) -> None:
        self._voiced, self._speaking = 0.0, False
        if on:
            self._hearing = self._hearing or self._service.subscribe_sound(self._sounded.emit)
            self._service.find_devices()
        elif self._hearing is not None:
            self._hearing()
            self._hearing = None
        if not on or self._closed():  # in a conversation the microphone is already open
            self._service.try_microphone(on)
        self.changed.emit()

    @Slot(object)
    def _heard(self, event: LiveSound) -> None:
        if isinstance(event, SpeechTrack):
            self._speaking = True
        elif isinstance(event, SpeechEnded):
            self._speaking = False
        elif isinstance(event, Level) and event.voice > _VOICE and not self._speaking and self._voiced < HEARD_S:
            self._voiced += _LEVEL_S
            if self._voiced >= HEARD_S:
                self.changed.emit()

    @Slot(object)
    def _follow(self, snapshot: LiveSnapshot) -> None:
        if self._leave is None:
            return
        talked, devices = not self._closed(), self._snapshot.devices
        self._snapshot = snapshot
        if snapshot.devices != devices:
            self.listed.emit()
        if talked and self._closed() and self._page in _LISTENS:
            self._service.try_microphone(True)
        self.models.show([_model_row(snapshot, pack) for pack in snapshot.models.packs])
        self.phrases.show([{"id": phrase.id, "name": phrase.name} for phrase in snapshot.phrases])
        self.changed.emit()

    # --- the models ---------------------------------------------------------------------------------

    def has(self, pack: PackId) -> bool:
        models = self._snapshot.models
        return pack in models.packs and pack not in models.missing

    @property
    def speaks(self) -> bool:
        return self._snapshot.models.speaks

    def _share(self) -> float:
        progress = self._snapshot.models.progress
        return progress.done / progress.total if progress is not None and progress.total else 0.0

    def _download_words(self) -> str:
        models = self._snapshot.models
        if models.progress is not None:
            now = models.progress
            return choices.progress(now.done, now.total, now.bytes_per_second)
        return labels.download_trouble(models.trouble) if models.trouble else ""

    def _name(self) -> str:
        """What the person has just written, before it is saved."""
        return str(self._values.value("name")).strip() or default_name(self._language())

    def _language(self) -> str:
        chosen = str(self._values.value("language"))
        return (active_language() if chosen == "interface" else chosen)[:2].lower()

    @property
    def has_all(self) -> bool:
        models = self._snapshot.models
        return bool(models.packs) and not models.missing

    complete = Property(bool, lambda self: self.has_all, notify=changed)
    downloading = Property(bool, lambda self: self._snapshot.models.progress is not None, notify=changed)
    share = Property(float, _share, notify=changed)
    downloadWords = Property(str, _download_words, notify=changed)  # noqa: N815 (QML)
    downloadFailed = Property(bool, lambda self: bool(self._snapshot.models.trouble), notify=changed)  # noqa: N815
    needed = Property(str, lambda self: choices.size(self._snapshot.models.download_bytes), notify=changed)
    hearing = Property(bool, lambda self: self.has("core"), notify=changed)
    speaking = Property(bool, lambda self: self.speaks, notify=changed)
    modelRows = Property(QObject, lambda self: self.models, constant=True)  # noqa: N815 (QML)

    @Slot()
    def install(self) -> None:
        self._service.install_models()

    @Slot()
    def pause(self) -> None:
        self._service.cancel_install()

    # --- the lists ----------------------------------------------------------------------------------

    languages = Property(list, lambda _self: choices.languages(), notify=reworded)
    interfaceLanguages = Property(list, lambda _self: choices.interface_languages(), notify=reworded)  # noqa: N815
    looks = Property(list, lambda _self: choices.looks(), notify=reworded)
    personalities = Property(list, lambda _self: choices.personalities(), notify=reworded)
    rules = Property(list, lambda self: self._rules(), notify=changed)
    remembered = Property(list, lambda self: self._remembered(), notify=changed)
    patiences = Property(list, lambda _self: choices.patiences(), notify=reworded)
    claudeModels = Property(list, lambda _self: choices.models(), notify=reworded)  # noqa: N815 (QML)
    permissions = Property(list, lambda _self: choices.permissions(), notify=reworded)
    dictationBars = Property(list, lambda _self: choices.dictation_bars(), notify=reworded)  # noqa: N815 (QML)
    voices = Property(list, lambda self: choices.voices(self._language()), notify=listed)
    voiceEnds = Property(list, lambda self: choices.voice_ends(self._language()), notify=listed)  # noqa: N815 (QML)
    voice = Property(str, lambda self: voice_of(self.live.voice, self._language()), notify=changed)
    recognizers = Property(list, lambda self: choices.recognizers(self._language()), notify=listed)
    microphones = Property(list, lambda self: self._devices("input"), notify=listed)
    loudspeakers = Property(list, lambda self: self._devices("output"), notify=listed)

    def _devices(self, side: str) -> list[choices.Option]:
        found = self._snapshot.devices
        names, current = (found.inputs, found.input) if side == "input" else (found.outputs, found.output)
        chosen = str(self._values.value(f"{side}_device"))
        listed = {"": _("The one Windows uses"), **{name: name for name in names}}
        if chosen and chosen not in listed:
            listed[chosen] = _("{device} (not connected)").format(device=chosen)
        return choices.options(listed, {"": current if not chosen else ""})

    # --- what the values look like ------------------------------------------------------------------

    name = Property(str, _name, notify=changed)
    problem = Property(str, lambda self: self._problem, notify=changed)
    values = Property(QObject, lambda self: self._values, constant=True)

    # --- the sound ----------------------------------------------------------------------------------

    def _echo_words(self) -> str:
        return {
            "": "",
            "none": _("The microphone does not hear me. You can interrupt me whenever you want."),
            "removed": _(
                "The microphone hears me, and I take my own voice away. You can interrupt me whenever you want."
            ),
            "left": _("The microphone hears a lot of my voice. Turn the volume down, or use headphones."),
        }[self._snapshot.echo]

    @property
    def heard_you(self) -> bool:
        return self._voiced >= HEARD_S

    heardYou = Property(bool, lambda self: self.heard_you, notify=changed)  # noqa: N815 (QML)
    echo = Property(str, _echo_words, notify=changed)
    echoLeft = Property(bool, lambda self: self._snapshot.echo == "left", notify=changed)  # noqa: N815 (QML)
    headphones = Property(bool, lambda self: self._snapshot.devices.headphones, notify=changed)

    @Slot()
    def tryVoice(self) -> None:  # noqa: N802 (QML)
        self._service.try_voice()

    @Slot(str)
    def sayName(self, whose: str) -> None:  # noqa: N802 (QML)
        """As it is written now: what was not saved yet is saved first."""
        self._to_say = "person" if whose == "person" else "companion"
        self.save()
        if not self._sent:
            self._say_name()

    def _say_name(self) -> None:
        whose, self._to_say = self._to_say, None
        if whose is not None:
            self._service.try_voice(whose)

    # --- the phrases that call it -------------------------------------------------------------------

    @property
    def recording_now(self) -> bool:
        return self._snapshot.recording.phase in ("opening", "listening", "paused")

    @property
    def waiting(self) -> bool:
        """It comes when it is called."""
        return bool(self._snapshot.phrases) and bool(self._values.value("wait_for_phrase"))

    @property
    def calls(self) -> int:
        return self._snapshot.calls

    @property
    def opened_by(self) -> StartedBy | Literal[""]:
        """Who opened the conversation; "" while it is closed."""
        return "" if self._closed() else self._snapshot.view.started_by

    phraseRows = Property(QObject, lambda self: self.phrases, constant=True)  # noqa: N815 (QML)
    recording = Property(str, lambda self: self._snapshot.recording.phase, notify=changed)
    takes = Property(int, lambda self: self._snapshot.recording.takes, notify=changed)
    takesNeeded = Property(int, lambda self: self._snapshot.recording.needed, notify=changed)  # noqa: N815 (QML)
    takeWords = Property(str, lambda self: labels.take(self._snapshot.recording), notify=changed)  # noqa: N815
    takeFailed = Property(  # noqa: N815 (QML)
        bool, lambda self: labels.take_failed(self._snapshot.recording), notify=changed
    )
    lastPhrase = Property(  # noqa: N815 (QML)
        str, lambda self: self._snapshot.phrases[-1].name if self._snapshot.phrases else "", notify=changed
    )
    takeName = Property(str, lambda self: self._snapshot.recording.name, notify=changed)  # noqa: N815 (QML)

    @Slot()
    def record(self) -> None:
        self._service.record_phrase()

    @Slot()
    def again(self) -> None:
        self._service.next_take()

    @Slot(str)
    def keepPhrase(self, name: str) -> None:  # noqa: N802 (QML)
        """Who records a phrase wants to use it."""
        self._service.save_phrase(name)
        self.put(wait_for_phrase=True)

    @Slot()
    def recordAgain(self) -> None:  # noqa: N802 (QML)
        """The last one did not work."""
        if self._snapshot.phrases:
            self._service.remove_phrase(self._snapshot.phrases[-1].id)
        self._service.record_phrase()

    @Slot()
    def cancelRecording(self) -> None:  # noqa: N802 (QML)
        self._service.cancel_recording()

    @Slot(str, str)
    def renamePhrase(self, phrase: str, name: str) -> None:  # noqa: N802 (QML)
        self._service.rename_phrase(phrase, name)

    @Slot(str)
    def removePhrase(self, phrase: str) -> None:  # noqa: N802 (QML)
        self._service.remove_phrase(phrase)

    # --- Claude -------------------------------------------------------------------------------------

    def _ask_claude(self) -> None:
        if not self._asking_claude:
            self._asking_claude = True
            self._shell.bridge.run_async(
                self._status, self._claude_told, lambda _error: self._claude_told(ClaudeStatus("unknown"))
            )

    def _claude_told(self, status: ClaudeStatus) -> None:
        self._asking_claude = False
        self._claude = status
        if status.state in ("missing", "signed_out") and self._page in _ASKS_CLAUDE:
            self._claude_again.start()
        self.changed.emit()

    def _claude_words(self) -> str:
        if self._claude is None:
            return _("Looking for Claude Code…")
        plan = self._claude.plan.replace("_", " ").title()
        return {
            "missing": _("Claude Code is not on this computer yet."),
            "signed_out": _("Claude Code is here, but nobody is signed in."),
            "ready": _("Signed in. Your plan: {plan}").format(plan=plan) if plan else _("Signed in."),
            "unknown": _("Claude Code is here. This version does not tell whether you are signed in."),
        }[self._claude.state]

    @property
    def claude_state(self) -> ClaudeState | Literal[""]:
        return self._claude.state if self._claude else ""

    claude = Property(str, lambda self: self.claude_state, notify=changed)
    claudeWords = Property(str, _claude_words, notify=changed)  # noqa: N815 (QML)
    claudeCommand = Property(  # noqa: N815 (QML)
        str,
        lambda self: INSTALL_COMMAND if self._claude and self._claude.state == "missing" else LOGIN_COMMAND,
        notify=changed,
    )

    @Slot()
    def solveClaude(self) -> None:  # noqa: N802 (QML)
        """Installs it, or signs in, in a terminal that the person sees."""
        if self._claude is None:
            return
        try:
            self._terminal(sign_in_script(self._claude.cli) if self._claude.cli else install_script())
        except OSError:
            log.warning("the terminal did not open", exc_info=True)
            self._problem = _("The terminal could not be opened. Run the command yourself, please.")
            self.changed.emit()

    # --- the shortcut -------------------------------------------------------------------------------

    def _shortcut(self) -> str:
        chord = str(self._values.value("talk_hotkey"))
        return display_chord(chord) if chord else ""

    shortcut = Property(str, _shortcut, notify=changed)  # the one that works now
    chord = Property(  # what its field shows: also the keys being held
        str, lambda self: self._held if self._capturing else self._shortcut(), notify=changed
    )
    capturing = Property(bool, lambda self: self._capturing, notify=changed)
    chordProblem = Property(  # noqa: N815 (QML)
        str,
        lambda self: "" if self._chord_check == "ok" else texts.hotkey_check_labels()[self._chord_check],
        notify=changed,
    )
    chordRule = Property(str, lambda _self: texts.hotkey_rule(), notify=reworded)  # noqa: N815 (QML)

    @Slot(bool)
    def capture(self, on: bool) -> None:
        """The next keys are the shortcut: meanwhile no other one of the app answers."""
        if on == self._capturing:
            return
        self._capturing, self._held = on, ""
        self._shell.bridge.run_serial(lambda: self._shell.controller.suspend_hotkeys(on))
        self.changed.emit()

    @Slot(int, int)
    def press(self, key: int, modifiers: int) -> None:
        held = Qt.KeyboardModifier(modifiers)
        if key == Qt.Key.Key_Escape and held == Qt.KeyboardModifier.NoModifier:
            self.capture(False)
            return
        if key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete) and held == Qt.KeyboardModifier.NoModifier:
            self.capture(False)
            self._chord_check = "ok"
            self.put(talk_hotkey="")
            return
        chord = chord_from_key(key, held)
        if chord is None:
            self._held = modifiers_display(held)
            self.changed.emit()
            return
        self.capture(False)
        self._shell.bridge.run_async(
            lambda: self._shell.controller.check_hotkey(chord, LIVE_HOTKEY_ACTION),
            lambda check: self._chord_checked(chord, check),
        )

    def _chord_checked(self, chord: str, check: HotkeyCheck) -> None:
        self._chord_check = check
        if check == "ok":
            self.put(talk_hotkey=chord)
        self.changed.emit()

    # --- the rest -----------------------------------------------------------------------------------

    def _dictation(self) -> str:
        chord = idle_chord(self._shell.bridge.snapshot, self._shell.settings())
        return display_chord(chord) if chord else ""

    dictationShortcut = Property(str, _dictation, notify=changed)  # noqa: N815 (QML)

    @Slot()
    def openDictation(self) -> None:  # noqa: N802 (QML)
        self._shell.show_status()

    @Slot()
    def openSettings(self) -> None:  # noqa: N802 (QML)
        self._shell.show_settings()

    @Slot(str)
    def open(self, link: str) -> None:
        self._browse(QUrl(link))

    @Slot(str)
    def speak(self, language: str) -> None:
        """Another language for the whole app, as soon as it is saved."""
        self.put(interface=language)
        self.save()


def _model_row(snapshot: LiveSnapshot, pack: PackId) -> dict[str, object]:
    known = PACKS[pack]
    name, about = choices.pack_words(pack)
    return {
        "id": pack,
        "name": name,
        "purpose": about,
        "size": choices.size(known.download_bytes),
        "licence": known.license,
        "link": known.license_url,
        "here": pack not in snapshot.models.missing,
    }
