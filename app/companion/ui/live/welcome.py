"""The first meeting (`welcome` in QML): the companion itself shows the way, step by step."""

from __future__ import annotations

from typing import Final, Literal, get_args

from PySide6.QtCore import Property, QObject, Signal, Slot

from app.companion.ui.live.setup import Setup
from app.companion.ui.live.stage import Stage
from app.i18n import _, active_language

Step = Literal["hello", "claude", "microphone", "voice", "call", "ready"]
STEPS: Final[tuple[Step, ...]] = get_args(Step)


class Welcome(QObject):
    changed = Signal()
    ended = Signal(bool)  # True: the person wants to talk now
    came = Signal()  # called by its phrase, in the test

    def __init__(self, setup: Setup, stage: Stage, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._setup = setup
        self._stage = stage
        self._step: Step | None = None
        self._aloud = True
        self._said = ""  # which line, to say each one once
        self._voiced = False  # it already had its voice
        self._calls = 0
        self._came = False  # when it was called, in the test
        self._met_claude = False  # that step was shown
        self._paused = False
        setup.changed.connect(self._react)

    @property
    def open(self) -> bool:
        return self._step is not None

    def begin(self) -> None:
        """Goes on where it was, if it was interrupted."""
        if self._step is None:
            self._voiced = self._setup.speaks
            self._met_claude = False
            self._stage.guide("")
            self._go("hello")

    def pause(self, paused: bool) -> None:
        """With the window closed it says nothing. It tells what happened meanwhile when it opens again."""
        self._paused = paused
        self._react()

    # --- the way ------------------------------------------------------------------------------------

    def _steps(self) -> tuple[Step, ...]:
        """Who already uses Claude Code has nothing to do there. A step that was shown stays: the way does not shrink."""
        skip = self._setup.claude_state == "ready" and not self._met_claude
        return tuple(step for step in STEPS if step != "claude" or not skip)

    def _go(self, step: Step) -> None:
        self._step = step
        self._met_claude = self._met_claude or step == "claude"
        self._calls = self._setup.calls
        self._came = False
        self._said = ""
        self.changed.emit()
        self._react()

    @Slot()
    def next(self) -> None:
        if self._step is None or self._step == "ready":
            return
        if self._step == "hello":
            self._setup.save()  # who they are, before anything is said
            self._setup.install()
        steps = self._steps()
        self._go(steps[steps.index(self._step) + 1])

    @Slot()
    def back(self) -> None:
        if self._step is not None and self._step != "hello":
            steps = self._steps()
            self._go(steps[steps.index(self._step) - 1])

    @Slot(bool)
    def finish(self, talk: bool) -> None:
        """Also in the middle: nobody is asked twice."""
        self._step = None
        self._stage.guide(None)
        self._stage.hush()
        self._setup.put(welcomed=True)
        self._setup.save()
        self.changed.emit()
        self.ended.emit(talk)

    # --- what it says -------------------------------------------------------------------------------

    @Slot()
    def _react(self) -> None:
        if self._step is None or self._paused:
            return
        calls, self._calls = self._calls, self._setup.calls
        if self._setup.opened_by == "person":  # with the shortcut: there is nothing left to show
            self.finish(talk=False)
            return
        if self._calls > calls and self._setup.waiting:
            if self._step == "ready":  # the best way to end: they called it, and it is listening
                self.finish(talk=False)
                return
            self._stage.rest()  # it was only to see whether it comes
            if self._step == "call":
                self._came = True
                self.came.emit()
        if self._setup.recording_now:
            return  # it would be recorded too
        line, words = self._line(self._step)
        line = f"{active_language()} {line}"  # in another language it is said again
        if self._setup.speaks and not self._voiced:
            self._voiced = True
            # there it speaks about something else; and a hello that has just begun begins again, aloud
            if self._step not in ("microphone", "voice") and not self._beginning():
                line, words = f"{line} voice", _("There it is! Now you can hear me.")
        elif self._said.removesuffix(" voice") == line:
            return
        self._said = line
        self._stage.guide(words, aloud=self._aloud)
        self.changed.emit()

    def _beginning(self) -> bool:
        """Nobody has missed its voice yet: when the window opens it takes a moment to know that it is here."""
        return self._step == "hello" and (not self._said or self._stage.miming)

    def _line(self, step: Step) -> tuple[str, str]:
        setup = self._setup
        if step == "hello":
            return "hello", _("Hi! I'm {name}. Let's get to know each other.").format(name=setup.name)
        if step == "claude":
            state = setup.claude_state
            return state or "looking", {
                "": _("I think with Claude. Let me see if it is here."),
                "unknown": _("I think with Claude, and it is here."),
                "missing": _("I think with Claude. Let's bring it to this computer."),
                "signed_out": _("I think with Claude. You only have to sign in."),
                "ready": _("Now I can think. Shall we go on?"),
            }[state]
        if step == "microphone":
            if setup.heard_you:
                return "heard", _("I can hear you!")
            return "microphone", _("Say anything, so that I know I can hear you.")
        if step == "voice":
            if setup.speaks:
                return "voice", _("And this is my voice. Do you like it?")
            return "soon", _("My voice is on its way. It will be here in a moment.")
        if step == "call":
            if self._came:
                return "came", _("You called? Here I am!")
            if setup.waiting:
                return "try", _("Got it. Now call me, let's see if it works.")
            return "call", _("When you need me, just call. What do you want to call me with?")
        if setup.has_all:
            return "talk", _("All set! Shall we talk?")
        return "wait", _("All set! I'll tell you when we can talk.")

    @Slot(bool)
    def speak(self, aloud: bool) -> None:
        self._aloud = aloud
        if not aloud:
            self._stage.hush()
        self.changed.emit()

    step = Property(str, lambda self: self._step or "", notify=changed)
    at = Property(int, lambda self: self._steps().index(self._step) if self._step else 0, notify=changed)
    count = Property(int, lambda self: len(self._steps()), notify=changed)
    aloud = Property(bool, lambda self: self._aloud, notify=changed)
    named = Property(bool, lambda self: self._setup.waiting, notify=changed)  # there is a phrase to call it with
    called = Property(bool, lambda self: self._came, notify=changed)  # and it came


__all__ = ["STEPS", "Step", "Welcome"]
