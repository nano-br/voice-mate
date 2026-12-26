"""The first meeting: the order of its steps, what it says and how it ends."""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

pytest.importorskip("PySide6")

from app.companion.assistant.claude_code import ClaudeStatus  # noqa: E402
from app.companion.live.contract import CallPhrase, LiveModels, LiveSnapshot  # noqa: E402
from app.companion.live.wakewords import RecordingView  # noqa: E402
from app.companion.ui.app import CompanionUi  # noqa: E402
from app.companion.ui.demo_controller import FakeController, FakeLiveService  # noqa: E402
from app.companion.ui.live import setup as setup_py  # noqa: E402
from app.companion.ui.live.setup import Setup  # noqa: E402
from app.companion.ui.live.stage import Stage  # noqa: E402
from app.companion.ui.live.welcome import STEPS, Welcome  # noqa: E402

Events = Callable[..., bool]
VOICE = LiveModels(("core", "voice"))
NO_VOICE = LiveModels(("core", "voice"), ("voice",))
PHRASE = (CallPhrase("a", "Ruby"),)


class Meeting:
    def __init__(self, ui: CompanionUi, live: FakeLiveService, events: Events) -> None:
        self.live, self.events = live, events
        self.claude = ClaudeStatus("missing")
        self.setup = Setup(ui, live, status=lambda: self.claude, terminal=lambda _script: None)
        self.stage = Stage(live, lambda: self.setup.live, lambda _remedy: None)
        self.welcome = Welcome(self.setup, self.stage)
        self.lines: list[tuple[str, bool]] = []
        self.ended: list[bool] = []
        self.welcome.ended.connect(self.ended.append)
        guide = self.stage.guide

        def heard(text: str | None, *, aloud: bool = True) -> None:
            if text:
                self.lines.append((text, aloud))
            guide(text, aloud=aloud)

        self.stage.guide = heard  # type: ignore[method-assign]

    def publish(self, **changes: object) -> None:
        self.live.publish(**changes)
        self.events()

    def begin(self, at: str = "hello") -> None:
        self.setup.visit("hello")  # as QML does: Claude is asked from the first step on
        assert self.events(lambda: bool(self.setup.claude_state))
        self.welcome.begin()
        while self.step != at:
            self.welcome.next()

    def mime_to_the_end(self) -> None:
        """Without a voice its lips take a few seconds for every line."""
        self.stage._stop_miming()

    @property
    def step(self) -> str:
        return str(self.welcome.property("step"))

    @property
    def last(self) -> str:
        return self.lines[-1][0]


@pytest.fixture
def live() -> FakeLiveService:
    return FakeLiveService(LiveSnapshot(name="Ruby", models=NO_VOICE))


@pytest.fixture
def meeting(
    ui: CompanionUi, live: FakeLiveService, monkeypatch: pytest.MonkeyPatch, process_events: Events
) -> Iterator[Meeting]:
    monkeypatch.setattr(setup_py, "SAVE_MS", 1)
    made = Meeting(ui, live, process_events)
    yield made
    made.setup.detach()
    made.stage.detach()
    process_events()


def test_the_steps_come_one_after_the_other_and_back(meeting: Meeting) -> None:
    meeting.begin()
    seen = [meeting.step]
    for _ in STEPS:
        meeting.welcome.next()
        seen.append(meeting.step)
    assert seen == [*STEPS, "ready"]
    assert (meeting.welcome.property("at"), meeting.welcome.property("count")) == (5, 6)
    meeting.welcome.back()
    assert meeting.step == "call"
    for _ in STEPS:
        meeting.welcome.back()
    assert meeting.step == "hello"


def test_the_step_of_claude_stays_in_the_way_once_it_was_shown(meeting: Meeting) -> None:
    meeting.begin("claude")
    meeting.claude = ClaudeStatus("ready")
    meeting.setup.visit("claude")
    assert meeting.events(lambda: meeting.setup.claude_state == "ready")
    assert (meeting.step, meeting.welcome.property("count")) == ("claude", 6)
    assert meeting.last == "Now I can think. Shall we go on?"
    meeting.welcome.next()
    assert (meeting.step, meeting.welcome.property("at"), meeting.welcome.property("count")) == ("microphone", 2, 6)
    meeting.welcome.back()
    assert meeting.step == "claude"


def test_who_already_has_claude_does_not_go_through_it(meeting: Meeting) -> None:
    meeting.claude = ClaudeStatus("ready")
    meeting.begin()
    assert meeting.welcome.property("count") == 5
    meeting.welcome.next()
    assert (meeting.step, meeting.welcome.property("at")) == ("microphone", 1)
    meeting.welcome.back()
    assert meeting.step == "hello"


def test_leaving_hello_saves_the_name_and_starts_the_download(meeting: Meeting, fake: FakeController) -> None:
    meeting.begin()
    meeting.setup.put(name="Bia")
    meeting.welcome.next()
    assert meeting.live.called("install_models") == [()]
    assert meeting.events(lambda: fake.settings().live.name == "Bia")


def test_each_line_is_said_once_and_only_by_the_lips_until_the_voice_is_here(meeting: Meeting) -> None:
    meeting.begin()
    meeting.publish(calls=1)
    meeting.publish(phrases=PHRASE)
    assert len(meeting.lines) == 1 and not meeting.live.called("say")
    meeting.mime_to_the_end()
    assert meeting.stage.property("hint") == meeting.last


def test_in_another_language_the_line_is_said_again_with_the_name_it_has_there(
    meeting: Meeting, speak_marked: Callable[..., None]
) -> None:
    meeting.publish(name="Rubi")  # of the language before: the service tells the new one later
    meeting.begin()
    speak_marked()
    meeting.setup.retranslate()
    meeting.setup.retranslate()
    assert meeting.lines[1:] == [("[Hi! I'm Ruby. Let's get to know each other.]", True)]


def test_with_the_voice_here_the_line_is_spoken(meeting: Meeting) -> None:
    meeting.publish(models=VOICE)
    meeting.begin()
    meeting.publish(calls=1)
    assert meeting.live.called("say") == [("Hi! I'm Ruby. Let's get to know each other.",)]


def test_it_says_that_its_voice_arrived_exactly_once(meeting: Meeting) -> None:
    meeting.begin()
    meeting.mime_to_the_end()
    meeting.publish(models=VOICE)
    meeting.publish(calls=1)
    meeting.welcome.next()
    assert [text.count("Now you can hear me") for text, _ in meeting.lines] == [0, 1, 0]


def test_the_news_of_its_voice_is_heard_aloud(meeting: Meeting) -> None:
    meeting.begin()
    meeting.mime_to_the_end()
    meeting.publish(models=VOICE)
    assert any("Now you can hear me" in str(args[0]) for args in meeting.live.called("say"))


def test_a_hello_that_had_only_begun_begins_again_aloud(meeting: Meeting) -> None:
    meeting.begin()
    meeting.publish(models=VOICE)  # it was here all the time, and takes a moment to be found
    meeting.publish(calls=1)
    assert [text for text, _aloud in meeting.lines] == ["Hi! I'm Ruby. Let's get to know each other."] * 2
    assert meeting.live.called("say") == [("Hi! I'm Ruby. Let's get to know each other.",)]


def test_it_says_hello_only_when_it_can_be_seen(meeting: Meeting) -> None:
    meeting.welcome.pause(True)
    meeting.begin()
    meeting.publish(models=VOICE)
    assert (meeting.step, meeting.lines) == ("hello", [])
    assert meeting.stage.property("hint") == ""  # and there is nothing else to read before it
    meeting.welcome.pause(False)
    assert meeting.live.called("say") == [("Hi! I'm Ruby. Let's get to know each other.",)]


def test_it_knows_its_name_when_the_meeting_begins_at_once(meeting: Meeting) -> None:
    meeting.welcome.begin()
    assert meeting.lines[0][0].startswith("Hi! I'm Ruby.")


def test_it_speaks_about_claude_even_before_knowing_whether_it_is_here(meeting: Meeting) -> None:
    meeting.events()
    meeting.welcome.begin()
    meeting.welcome.next()
    assert meeting.last.startswith("I think with Claude")


@pytest.mark.parametrize("phase", ["opening", "listening", "paused"])
def test_nothing_is_said_while_a_phrase_is_being_recorded(meeting: Meeting, phase: str) -> None:
    meeting.begin("call")
    meeting.publish(recording=RecordingView(phase=phase))  # type: ignore[arg-type]
    meeting.setup.put(wait_for_phrase=True)
    said = len(meeting.lines)
    meeting.publish(phrases=PHRASE)
    assert len(meeting.lines) == said
    meeting.publish(recording=RecordingView())
    assert meeting.last.startswith("Got it. Now call me")


def _with_a_phrase(meeting: Meeting, step: str) -> None:
    meeting.begin(step)
    meeting.setup.put(wait_for_phrase=True)
    meeting.publish(phrases=PHRASE)


def test_being_called_in_the_test_is_noticed_and_it_goes_back_to_rest(meeting: Meeting) -> None:
    came: list[bool] = []
    meeting.welcome.came.connect(lambda: came.append(True))
    _with_a_phrase(meeting, "call")
    assert meeting.last.startswith("Got it") and meeting.welcome.property("named") is True
    meeting.publish(calls=1)
    assert came == [True] and meeting.welcome.property("called") is True
    assert meeting.live.called("rest") == [()]
    assert meeting.last == "You called? Here I am!" and not meeting.ended


def test_being_called_when_all_is_ready_ends_the_meeting(meeting: Meeting) -> None:
    _with_a_phrase(meeting, "ready")
    meeting.publish(calls=1)
    assert meeting.ended == [False] and not meeting.welcome.open


@pytest.mark.parametrize("step", STEPS)
def test_a_conversation_the_person_opens_ends_the_meeting_in_any_step(meeting: Meeting, step: str) -> None:
    meeting.begin(step)
    meeting.live.show(phase="attentive", started_by="person")
    assert meeting.events(lambda: bool(meeting.ended))
    assert meeting.ended == [False] and meeting.step == ""


@pytest.mark.parametrize("step", STEPS)
def test_what_it_says_itself_does_not_end_the_meeting(meeting: Meeting, step: str) -> None:
    meeting.begin(step)
    meeting.live.show(phase="speaking", started_by="")
    meeting.live.show(phase="off", started_by="")
    meeting.events(lambda: False, 0.05)
    assert not meeting.ended and meeting.step == step


def test_finishing_in_the_middle_is_remembered(meeting: Meeting, fake: FakeController) -> None:
    meeting.begin("microphone")
    meeting.welcome.finish(True)
    assert meeting.ended == [True] and not meeting.welcome.open
    assert meeting.stage.property("hint") != meeting.last
    assert meeting.events(lambda: fake.settings().live.welcomed)


def test_beginning_again_goes_on_where_it_was(meeting: Meeting) -> None:
    meeting.begin("voice")
    said = len(meeting.lines)
    meeting.welcome.begin()
    assert meeting.step == "voice" and len(meeting.lines) == said


def test_told_to_be_quiet_it_hushes_and_goes_on_without_sound(meeting: Meeting) -> None:
    meeting.publish(models=VOICE)
    meeting.begin()
    meeting.welcome.speak(False)
    meeting.welcome.next()
    assert meeting.welcome.property("aloud") is False and meeting.live.called("hush")
    assert meeting.lines[-1][1] is False
