"""What the QML of the live conversation sees of it, and what it asks."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QGuiApplication  # noqa: E402

from app.companion.contract import LiveSettings  # noqa: E402
from app.companion.live.contract import (  # noqa: E402
    LiveAsk,
    LiveLine,
    LiveModels,
    LiveNote,
    LiveTask,
)
from app.companion.ui.demo_controller import FakeLiveService  # noqa: E402
from app.companion.ui.live.stage import Stage  # noqa: E402
from app.protocol.live import Level  # noqa: E402

Events = Callable[..., bool]
TASK = LiveTask(1, "book the table", step="browsing")
ASKING = LiveTask(1, "book the table", ask=LiveAsk("Can I?", "run it"))
NOTE = LiveNote(1, "milk")
MISSING = LiveModels(packs=("voice",), missing=("voice",))
HERE = LiveModels(packs=("voice",))


@dataclass
class Room:
    service: FakeLiveService
    stage: Stage
    events: Events
    remedies: list[str] = field(default_factory=list)
    signals: list[str] = field(default_factory=list)

    def get(self, name: str) -> Any:  # noqa: ANN401
        return self.stage.property(name)

    def show(self, **view: object) -> None:
        self.service.show(**view)
        self.events()

    def publish(self, **changes: object) -> None:
        self.service.publish(**changes)
        self.events()


@pytest.fixture
def room(process_events: Events) -> Iterator[Room]:
    service, remedies = FakeLiveService(), list[str]()
    stage = Stage(service, lambda: LiveSettings(talk_hotkey=""), remedies.append)
    room = Room(service, stage, process_events, remedies)
    for name in ("noted", "interrupted", "finished", "told"):
        getattr(stage, name).connect(lambda name=name: room.signals.append(name))
    process_events()
    yield room
    stage.detach()


@pytest.mark.parametrize(
    ("phase", "act", "tone"),
    [
        ("off", "idle", "off"),
        ("starting", "idle", "starting"),
        ("asleep", "sleeping", "asleep"),
        ("attentive", "listening", "attentive"),
        ("hearing", "listening", "hearing"),
        ("thinking", "thinking", "thinking"),
        ("speaking", "speaking", "speaking"),
    ],
)
def test_every_phase_has_its_act_and_colour(room: Room, phase: str, act: str, tone: str) -> None:
    room.show(phase=phase)
    assert (room.get("act"), room.get("tone")) == (act, tone)
    assert room.get("talking") is (phase not in ("off", "asleep"))
    assert room.get("speaking") is (phase == "speaking")
    assert room.get("status")


def test_it_has_the_mood_of_its_words_and_keeps_it_when_they_are_over(room: Room) -> None:
    room.show(phase="speaking", started_by="person", mood="curious")
    assert room.get("mood") == "curious"
    room.show(phase="attentive")
    assert room.get("mood") == "curious"
    room.show(mood="")
    assert room.get("mood") == ""


def test_it_is_glad_while_it_shows_the_way(room: Room) -> None:
    room.stage.guide("Hello there.", aloud=False)
    assert room.get("mood") == "happy"
    room.stage.guide(None)
    assert room.get("mood") == ""
    room.show(phase="speaking", started_by="")  # the words of the interface, with its voice
    assert room.get("mood") == "happy"


def test_it_takes_note_only_when_one_arrives_as_the_person_speaks(room: Room) -> None:
    room.show(phase="hearing")
    room.show(notes=(NOTE,))
    assert (room.get("act"), room.get("lastNote"), room.signals) == ("noting", "milk", ["noted"])
    room.show(phase="attentive")
    room.show(phase="hearing")
    assert room.get("act") == "listening"


def test_a_note_that_arrives_while_it_thinks_counts_when_the_person_goes_on(room: Room) -> None:
    room.show(phase="thinking", notes=(NOTE,))
    room.show(phase="hearing")
    assert room.get("act") == "noting"


@pytest.mark.parametrize("why", ["muted", "held"])
@pytest.mark.parametrize(("phase", "deaf"), [("attentive", True), ("hearing", True), ("speaking", False)])
def test_it_looks_deaf_only_in_conversation(room: Room, why: str, phase: str, deaf: bool) -> None:
    room.show(phase=phase, **{why: True})
    assert (room.get("act") == "muted") is deaf
    assert (room.get("tone") == "muted") is deaf


@pytest.mark.parametrize("reason", ["news", "ask"])
def test_it_wakes_up_when_it_has_something_to_say(room: Room, reason: str) -> None:
    room.show(phase="asleep")
    assert room.get("asleep") is True
    if reason == "news":
        room.stage.tell("The table is booked")
    else:
        room.show(tasks=(ASKING,))
    assert (room.get("asleep"), room.get("act"), room.get("tone")) == (False, "listening", "attentive")
    assert room.get("asking") is (reason == "ask")
    assert room.get("news") == ("The table is booked" if reason == "news" else "")
    room.stage.tell("")
    assert room.get("news") == ""
    assert room.signals == ["told"]


def test_a_cut_reply_is_an_interruption(room: Room) -> None:
    line = LiveLine(1, "assistant", "well")
    room.show(phase="speaking", lines=(line,))
    room.show(phase="hearing", lines=(LiveLine(1, "assistant", "we", cut=True),))
    assert room.signals == ["interrupted"]
    room.show(phase="attentive")
    assert room.signals == ["interrupted"]


def test_one_question_at_a_time_and_the_first_one_first(room: Room) -> None:
    other = LiveTask(2, "send the invoice", ask=LiveAsk("Can I?", "send it"))
    assert (room.get("asking"), room.get("askingTask")) == (False, 0)
    room.show(tasks=(TASK,))
    assert room.get("askingTask") == 0
    room.show(tasks=(TASK, other))
    assert (room.get("asking"), room.get("askingTask")) == (True, 2)
    room.show(tasks=(ASKING, other))
    assert room.get("askingTask") == 1
    room.show(tasks=(TASK, other))  # the first one was answered
    assert room.get("askingTask") == 2


def test_a_task_is_finished_once_when_it_becomes_done(room: Room) -> None:
    room.show(tasks=(TASK,))
    assert room.signals == []
    done = LiveTask(1, TASK.request, state="done", result="yes")
    room.show(tasks=(done,))
    room.show(tasks=(done,), phase="attentive")
    assert room.signals == ["finished"]


def test_the_rows_follow_the_conversation(room: Room) -> None:
    room.show(tasks=(ASKING,), notes=(NOTE,), lines=(LiveLine(3, "person", "hi"),))
    assert room.stage.notes.rows == ({"id": 1, "text": "milk", "before": ""},)
    assert room.stage.lines.rows == ({"id": 3, "who": "person", "text": "hi", "cut": False},)
    (task,) = room.stage.tasks.rows
    assert (task["step"], task["asks"], task["exactly"]) == ("Waiting for your answer", "Can I?", "run it")


def test_what_was_heard_stays_until_the_answer(room: Room) -> None:
    room.show(phase="hearing", partial="buy mi", stable=4)
    assert (room.get("heard"), room.get("stable")) == ("buy mi", 4)
    room.show(phase="thinking", partial="", stable=0, lines=(LiveLine(1, "person", "buy milk"),))
    assert (room.get("heard"), room.get("stable")) == ("buy milk", 8)
    room.show(phase="speaking")
    assert (room.get("heard"), room.get("stable")) == ("", 0)


def test_commands_reach_the_service(room: Room) -> None:
    stage = room.stage
    stage.talk()
    stage.rest()
    stage.hush()
    stage.mute(True)
    stage.write("  hi  ")
    stage.write("   ")
    stage.clear()
    stage.removeNote(3)
    stage.decide(1, False)
    stage.cancelTask(2)
    assert room.service.calls == [
        ("talk", ()),
        ("rest", ()),
        ("hush", ()),
        ("mute", (True,)),
        ("write", ("hi",)),
        ("clear", ()),
        ("remove_note", (3,)),
        ("decide", (1, False)),
        ("cancel_task", (2,)),
    ]


def test_the_notes_are_copied_as_a_list(room: Room) -> None:
    room.show(notes=(NOTE, LiveNote(2, "bread")))
    room.stage.copyNotes()
    assert QGuiApplication.clipboard().text() == "- milk\n- bread"


@pytest.mark.parametrize(
    ("notes", "tasks", "text"),
    [(0, 0, ""), (2, 0, "Notes: 2"), (0, 1, "Tasks: 1"), (2, 1, "Notes: 2  ·  Tasks: 1")],
)
def test_the_panel_button_counts_what_is_inside(room: Room, notes: int, tasks: int, text: str) -> None:
    room.show(notes=(NOTE,) * notes, tasks=(TASK,) * tasks)
    assert room.stage.property("things") == text


def test_once_detached_nothing_changes(room: Room) -> None:
    room.stage.detach()
    room.show(phase="speaking")
    room.service.sound(Level(mic=1.0, voice=1.0))
    room.events()
    room.stage.pulse.advance(0.2)
    assert room.get("phase") == "off"
    assert room.stage.snapshot.view.phase == "off"
    assert room.stage.pulse.property("heard") == 0.0
