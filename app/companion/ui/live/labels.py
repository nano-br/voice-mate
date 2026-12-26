"""The words of the live conversation's window that depend on what is happening.

Fixed words are written in the QML files with the same `_()` (window.py gives it to them).
"""

from __future__ import annotations

from typing import Literal

from app.companion.live.contract import LiveTrouble, LiveView, TaskStep
from app.companion.live.wakewords import RecordingView
from app.i18n import _
from app.modelstore.downloader import DownloadErrorCode

# What the window offers to do about a problem.
Remedy = Literal["", "claude", "sound", "devices", "privacy", "models", "logs"]


def deaf(view: LiveView) -> bool:
    """In conversation, but what the person says does not arrive."""
    return (view.muted or view.held) and view.phase in ("attentive", "hearing")


def status(view: LiveView) -> str:
    """The pill: what it is doing, in one or two words."""
    if deaf(view):
        return _("Paused") if view.held else _("Microphone muted")
    return {
        "off": _("Resting"),
        "starting": _("Waking up"),
        "asleep": _("Waiting for your call"),
        "attentive": _("I'm all ears"),
        "hearing": _("Listening"),
        "thinking": _("Thinking"),
        "speaking": _("Speaking"),
    }[view.phase]


def hint(view: LiveView, chord: str, phrase: str) -> str:
    """Under the fox while nobody is speaking: what the person can do now."""
    if view.phase == "off":
        return (
            _("Press {shortcut} or the button to talk").format(shortcut=chord)
            if chord
            else _("Press the button to talk")
        )
    if view.phase == "asleep":
        return _("Say “{phrase}” to call me").format(phrase=phrase) if phrase else _("Say your phrase to call me")
    if view.phase == "attentive" and view.held:
        return _("I don't listen while you dictate")
    if view.phase == "attentive" and view.muted:
        return _("I can't hear you while the microphone is muted")
    if view.phase == "attentive":
        return _("Just talk. You can interrupt me whenever you want")
    return ""


def trouble(what: LiveTrouble) -> tuple[str, Remedy]:
    known: dict[LiveTrouble, tuple[str, Remedy]] = {
        "microphone_missing": (_("I found no microphone on this computer."), "sound"),
        "microphone_denied": (_("Windows does not let me use the microphone."), "privacy"),
        "microphone_failed": (_("The microphone stopped working."), "devices"),
        "speaker_failed": (_("The loudspeaker stopped working."), "devices"),
        "model_missing": (_("My voice and my hearing are not downloaded yet."), "models"),
        "model_broken": (_("A downloaded file is damaged. Downloading it again fixes it."), "models"),
        "recognition_failed": (_("I could not understand what I heard. The log says why."), "logs"),
        "voice_failed": (_("My voice failed. The log says why."), "logs"),
        "internal": (_("Something went wrong here. The log says why."), "logs"),
        "no_cli": (_("I need Claude Code on this computer to think."), "claude"),
        "signed_out": (_("I am not signed in to Claude."), "claude"),
        "limit": (_("Your Claude plan has reached its limit for now."), ""),
        "offline": (_("There is no internet connection."), ""),
        "broken": (_("Claude did not answer. The log says why."), "logs"),
    }
    return known[what]


def remedy(what: Remedy) -> str:
    """The button beside a problem."""
    return {
        "": "",
        "claude": _("Sign in"),
        "sound": _("Open the sound settings"),
        "devices": _("Choose another one"),
        "privacy": _("Allow the microphone"),
        "models": _("Download"),
        "logs": _("Open the log"),
    }[what]


def download_trouble(what: DownloadErrorCode) -> str:
    return {
        "offline": _("There is no internet connection. What was downloaded is kept."),
        "server": _("The server did not answer. Try again in a while."),
        "disk_full": _("There is not enough free space on the disk."),
        "disk": _("The files could not be written to the disk."),
        "corrupted": _("A file arrived damaged. Try again."),
        "cancelled": "",
    }[what]


def take_failed(recording: RecordingView) -> bool:
    """`take` says what went wrong."""
    return recording.unsaved or (recording.phase != "complete" and recording.verdict not in ("", "good"))


def take(recording: RecordingView) -> str:
    """While a phrase is recorded: what to do now, or what was wrong with the last take."""
    if recording.phase == "opening":
        return _("One moment…")
    if recording.unsaved:
        return _("I could not save it. Is the disk full? Your recording is still here: try again.")
    if recording.phase == "complete":
        return _("That's it! Now I know how you call me.")
    if recording.phase == "closed":
        return ""
    wrong = {
        "too_short": _("That was very short. Use two or more words."),
        "too_long": _("That was long. A few words are enough."),
        "too_quiet": _("I almost didn't hear you. Come a little closer."),
        "too_different": _("That sounded different from the others. Say it the way you always would."),
        "nothing_heard": _("I heard nothing. Shall we try again?"),
    }
    if recording.verdict in wrong:
        return wrong[recording.verdict]
    if recording.takes == 0:
        return _("Say your phrase now")
    if recording.takes == recording.needed - 1:
        return _("Good. One last time")
    return _("Good. Once more")


def step(what: TaskStep) -> str:
    return {
        "waiting": _("Waiting for your answer"),
        "thinking": _("Thinking"),
        "reading": _("Reading"),
        "searching": _("Searching"),
        "browsing": _("Searching the web"),
        "running": _("Running"),
        "writing": _("Writing"),
    }[what]
