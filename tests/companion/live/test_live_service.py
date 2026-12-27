"""The live service: what it starts, when it lets go, and what the interface is told."""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable, Iterator, Sequence
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import pytest
from live_bench import ScriptedChild, ScriptedEngine

from app.companion.contract import CompanionSettings, LiveSettings
from app.companion.live import models
from app.companion.live.contract import DictationLost, DictationNews, DictationView, LiveSnapshot, LiveSound
from app.companion.live.conversation import Conversation
from app.companion.live.models import Machine
from app.companion.live.openers import openers
from app.companion.live.service import IDLE_TICK_S, KEEP_S, TICK_S, LiveServiceImpl
from app.companion.live.voices import VOICES, voice_of
from app.companion.live.wakewords import TAKES, PhraseBook
from app.modelstore.catalog import PackId
from app.modelstore.downloader import DownloadError, Progress
from app.protocol.live import (
    Configure,
    DevicesFound,
    Dictate,
    DictationEnded,
    DictationOpened,
    DictationText,
    EchoProbe,
    EchoProbeResult,
    Enroll,
    Level,
    Say,
    SetActivity,
    SpokenName,
    Stage,
    Take,
    TurnEnded,
    WakePhrase,
    Woke,
)


class HandDriven:
    """The queue of the service: nothing runs until the test says so."""

    def __init__(self) -> None:
        self.tasks: queue.Queue[Callable[[], None]] = queue.Queue()
        self.later: list[Callable[[], None]] = []
        self.waits: list[float] = []
        self.post = self.tasks.put

    def call_later(self, delay_s: float, task: Callable[[], None]) -> None:
        self.later.append(task)
        self.waits.append(delay_s)

    def stop(self) -> None: ...

    def join(self, timeout: float) -> None: ...

    def run(self, wait: float = 0.05) -> None:
        """Everything that was asked for, until nothing comes for a moment. `wait`: for the first one."""
        while True:
            try:
                self.tasks.get(timeout=wait)()
            except queue.Empty:
                return
            wait = 0.05


class ServiceBench:
    def __init__(self, folder: Path, live: LiveSettings) -> None:
        self.installed: set[PackId] = {"stt-quality", "voice", "voice-pt", "core"}
        self.settings = CompanionSettings(engine_mode="wsl2", language="pt-BR", live=live)
        self.now = 100.0
        self.queue = HandDriven()
        self.engines: list[ScriptedEngine] = []
        self.children: list[ScriptedChild] = []
        self.wanted: list[Sequence[PackId]] = []
        self.trouble: DownloadError | None = None
        self.halfway = False  # the download stops for a while before the last pack
        self.no_engine = False  # its program is missing, or something does not let it run
        self.rest = threading.Event()
        self.sounds: list[LiveSound] = []
        self.service = LiveServiceImpl(
            lambda: self.settings,
            lambda: "pt-BR",
            wishes=lambda _assistant: "",
            folder=folder / "live",
            models_dir=folder / "models",
            phrases_path=folder / "phrases.json",
            memory_path=folder / "memory.json",
            log_file=folder / "engine.log",
            machine=Machine(16, 8),
            queue=self.queue,
            clock=lambda: self.now,
            today=lambda: datetime(2026, 12, 23, 9, 5),
            spawn_engine=self._spawn_engine,
            spawn_child=self._spawn_child,
            find_cli=lambda _environ: "claude",
            fetch=self._fetch,
        )
        self.service.subscribe_sound(self.sounds.append)

    def _spawn_engine(self, _command: Sequence[str], _log_file: Path) -> ScriptedEngine:
        if self.no_engine:
            raise FileNotFoundError("VoiceMateEngine.exe")
        self.engines.append(ScriptedEngine())
        return self.engines[-1]

    def _spawn_child(self, command: list[str], cwd: Path, env: dict[str, str]) -> ScriptedChild:
        self.children.append(ScriptedChild(command, cwd, env))
        self.children[-1].put('{"type": "system", "subtype": "init"}')
        self.children[-1].put('{"type": "result", "subtype": "success"}')  # it is awake
        return self.children[-1]

    def _fetch(self, packs: Sequence[PackId], tell: Callable[[Progress], None], _cancel: object) -> None:
        self.wanted.append(packs)
        if self.trouble is not None:
            raise self.trouble
        for number, pack in enumerate(packs[: -1 if self.halfway else None]):
            self.installed.add(pack)
            tell(Progress(pack, number + 1, len(packs), 1e6, "installed"))
        if self.halfway:
            self.rest.wait(5)

    def missing(self, _root: Path, packs: Sequence[PackId]) -> tuple[PackId, ...]:
        return tuple(pack for pack in packs if pack not in self.installed)

    @property
    def snapshot(self) -> LiveSnapshot:
        return self.service.snapshot()

    @property
    def engine(self) -> ScriptedEngine:
        return self.engines[-1]

    def does(self, *actions: Callable[[], None]) -> None:
        for action in actions:
            action()
            self.queue.run()

    def tells(self, *events: object) -> None:
        for event in events:
            self.engine.says(event)  # type: ignore[arg-type]
        assert self.engine.was_heard()
        self.queue.run()

    def loses_the_engine(self) -> None:
        self.engine.dies()
        self.queue.run(wait=5)

    def told(self, kind: type) -> list[object]:
        return [message for message in self.engine.told if isinstance(message, kind)]

    def passes(self, seconds: float) -> None:
        self.now += seconds
        ticks, self.queue.later = self.queue.later, []
        for tick in ticks:
            tick()
        self.queue.run()


Make = Callable[[LiveSettings], ServiceBench]


@pytest.fixture
def make(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Make]:
    def bench(live: LiveSettings) -> ServiceBench:
        made = ServiceBench(tmp_path, live)
        monkeypatch.setattr(models, "missing", made.missing)
        benches.append(made)
        return made

    benches: list[ServiceBench] = []
    yield bench
    for made in benches:
        made.rest.set()


@pytest.fixture
def bench(make: Make) -> ServiceBench:
    return make(LiveSettings())


def test_nothing_runs_until_somebody_wants_to_talk(bench: ServiceBench) -> None:
    bench.does(bench.service.start)
    assert (bench.engines, bench.children) == ([], [])

    bench.does(bench.service.talk)
    assert len(bench.engines) == len(bench.children) == 1
    assert bench.snapshot.view.phase == "starting"
    assert bench.snapshot.calls == 1

    bench.tells(Stage("ready"), Level(0.1, 0.0))
    assert bench.told(SetActivity) == [SetActivity("live")]
    assert bench.snapshot.view.phase == "attentive"
    assert bench.sounds == [Level(0.1, 0.0)]

    bench.does(bench.service.talk)
    assert bench.told(SetActivity)[-1] == SetActivity("off")
    assert bench.snapshot.calls == 1


def test_the_engine_gets_what_the_settings_say(bench: ServiceBench) -> None:
    bench.settings = replace(bench.settings, live=LiveSettings(voice="6", volume=0.5, language="en"))
    bench.does(bench.service.talk)

    first = bench.engine.told[0]
    assert isinstance(first, Configure)
    assert (first.stt_pack, first.voice_pack, first.language) == ("stt-quality", "voice", "en")
    assert (first.voice, first.volume) == (4, 0.5)
    assert bench.snapshot.name == "Ruby"

    bench.settings = replace(bench.settings, live=LiveSettings(voice="6", name="Pipoca"))
    bench.does(bench.service.apply_settings)
    brazilian = bench.told(Configure)[-1]  # in the language of the application
    assert isinstance(brazilian, Configure)
    usual = VOICES[voice_of("auto", "pt")]
    assert (brazilian.voice_pack, brazilian.voice, brazilian.language) == ("voice-pt", usual.speaker, "pt")
    assert bench.snapshot.name == "Pipoca"


def test_the_talker_begins_with_words_whose_sound_is_ready(bench: ServiceBench) -> None:
    bench.does(bench.service.talk)
    bench.tells(Stage("ready"))
    config = bench.engine.told[0]
    assert isinstance(config, Configure)

    ready = [saying.text for saying in config.ready]
    words = [opener.text for opener in openers("pt")]
    assert words == ready[-len(words) :]
    assert len(ready) == len(words) + 6  # the greetings and what fills a silence come first
    assert " ".join(words) in bench.children[-1].brief


def test_a_voice_has_its_own_pace_and_the_person_changes_it_and_the_size(bench: ServiceBench) -> None:
    bench.settings = replace(bench.settings, live=LiveSettings(voice="beatriz-lively", voice_speed=1.2, voice_size=0.8))
    bench.does(bench.service.talk)
    small = bench.engine.told[0]
    assert isinstance(small, Configure)
    assert (small.voice_speed, small.voice_size) == pytest.approx((1.2, 0.8))

    bench.settings = replace(bench.settings, live=LiveSettings(voice="3", language="en", voice_speed=1.2))
    bench.does(bench.service.apply_settings)
    other = bench.told(Configure)[-1]
    assert isinstance(other, Configure)
    assert (other.voice_speed, other.voice_size) == pytest.approx((1.26, 1.0))


def test_without_the_models_it_only_appears_to_say_so(bench: ServiceBench) -> None:
    bench.installed.clear()
    bench.does(bench.service.start, bench.service.talk)

    assert bench.engines == []
    assert bench.snapshot.calls == 1
    assert bench.snapshot.models.missing == ("core", "voice-pt", "stt-quality")
    assert bench.snapshot.models.download_bytes > 100_000_000

    bench.does(bench.service.install_models)
    assert bench.wanted == [("core", "voice-pt", "stt-quality")]
    assert (bench.snapshot.models.missing, bench.snapshot.models.progress) == ((), None)

    bench.does(bench.service.talk)
    assert len(bench.engines) == 1


def test_a_download_that_stops_says_why(bench: ServiceBench) -> None:
    bench.installed.clear()
    bench.trouble = DownloadError("offline", "no route")
    bench.does(bench.service.start, bench.service.install_models)

    assert bench.snapshot.models.trouble == "offline"
    assert bench.snapshot.models.missing

    bench.trouble = DownloadError("cancelled", "")
    bench.does(bench.service.install_models)
    assert bench.snapshot.models.trouble == ""


def test_it_lets_go_of_the_memory_after_a_while(bench: ServiceBench) -> None:
    bench.does(bench.service.talk)
    bench.tells(Stage("ready"))
    bench.passes(KEEP_S / 2)
    assert bench.snapshot.view.phase == "off"  # nobody said anything for minutes

    bench.passes(1)
    bench.passes(KEEP_S + 1)
    assert bench.engine.ended
    assert not bench.queue.later

    bench.does(bench.service.talk)
    assert len(bench.engines) == len(bench.children) == 2


def test_it_waits_for_the_phrase_from_the_start(tmp_path: Path, make: Make) -> None:
    PhraseBook(tmp_path / "phrases.json").add(WakePhrase("a", "Oi, Rubi", ("t",), ("oi rubi",), 0.35))
    bench = make(LiveSettings(wait_for_phrase=True))
    bench.does(bench.service.start)
    bench.tells(Stage("ready"))

    assert bench.told(SetActivity)[-1] == SetActivity("standby")
    assert bench.snapshot.view.phase == "asleep"
    assert [phrase.name for phrase in bench.snapshot.phrases] == ["Oi, Rubi"]

    bench.does(lambda: bench.service.remove_phrase("a"))
    assert bench.told(SetActivity)[-1] == SetActivity("off")


def test_an_engine_that_came_back_by_itself_is_not_forgotten(tmp_path: Path, make: Make) -> None:
    PhraseBook(tmp_path / "phrases.json").add(WakePhrase("a", "Oi, Rubi", ("t",), ("oi rubi",), 0.35))
    bench = make(LiveSettings(wait_for_phrase=True))
    bench.does(bench.service.start)
    bench.tells(Stage("ready"))
    bench.loses_the_engine()
    ticks, restart = bench.queue.later[:-1], bench.queue.later[-1]
    bench.queue.later.clear()
    for tick in ticks:
        tick()
    assert bench.queue.later == []  # nothing runs: nothing to look after

    restart()
    assert len(bench.engines) == 2
    bench.tells(Stage("ready"), Woke("a", 0.2, 1.0))
    assert bench.snapshot.view.phase == "attentive"
    bench.passes(2.0)
    assert bench.snapshot.view.phase == "thinking"  # it noticed the silence, and says hello


def test_it_comes_when_it_is_called_even_if_it_cannot_talk_yet(tmp_path: Path, make: Make) -> None:
    PhraseBook(tmp_path / "phrases.json").add(WakePhrase("a", "Oi, Rubi", ("t",), ("oi rubi",), 0.35))
    bench = make(LiveSettings(wait_for_phrase=True))
    bench.does(bench.service.start)
    bench.tells(Stage("missing", packs=("stt-quality",), can=("hear", "speak")), Woke("a", 0.2, 1.0))
    assert (bench.snapshot.calls, bench.snapshot.view.phase) == (1, "asleep")

    bench.does(lambda: bench.service.try_microphone(True))
    bench.tells(Woke("a", 0.2, 2.0))  # only the test of the microphone hears it
    assert bench.snapshot.calls == 1

    bench.does(lambda: bench.service.try_microphone(False))
    bench.tells(Stage("ready"), Woke("a", 0.2, 3.0))
    assert (bench.snapshot.calls, bench.snapshot.view.started_by) == (2, "phrase")


def test_a_phrase_is_recorded_whatever_happens_to_the_engine(bench: ServiceBench) -> None:
    bench.does(bench.service.record_phrase)
    assert bench.snapshot.recording.phase == "opening"
    assert not bench.told(Enroll)

    bench.tells(Stage("ready"))
    assert bench.told(SetActivity)[-1] == SetActivity("standby")
    phrase = bench.told(Enroll)[-1].phrase  # type: ignore[attr-defined]
    bench.tells(Take(phrase, "good", "t1", "Oi, Rubi."))
    assert bench.told(Enroll)[-1] == Enroll("start", phrase, ("t1",))

    bench.tells(Stage("loading"), Stage("ready"))  # it had to start again: the takes are ours
    assert bench.told(Enroll)[-1] == Enroll("start", phrase, ("t1",))
    for number in range(1, TAKES):
        bench.tells(Take(phrase, "good", f"t{number + 1}", "Oi, Rubi."))
    assert bench.snapshot.recording.phase == "complete"

    bench.does(lambda: bench.service.save_phrase("Oi, Rubi"))
    assert [known.name for known in bench.snapshot.phrases] == ["Oi, Rubi"]
    assert bench.told(Configure)[-1].wake_phrases[0].takes == ("t1", "t2", "t3", "t4")  # type: ignore[attr-defined]
    assert bench.told(SetActivity)[-1] == SetActivity("off")
    assert bench.snapshot.recording.phase == "closed"


def test_a_phrase_that_cannot_be_kept_waits_for_another_try(
    bench: ServiceBench, monkeypatch: pytest.MonkeyPatch
) -> None:
    bench.does(bench.service.record_phrase)
    bench.tells(Stage("ready"))
    phrase = bench.told(Enroll)[-1].phrase  # type: ignore[attr-defined]
    for number in range(TAKES):
        bench.tells(Take(phrase, "good", f"t{number}", "Oi, Rubi."))

    def full(_book: PhraseBook, _phrases: object) -> None:
        raise OSError("no space left")

    with monkeypatch.context() as disk:
        disk.setattr(PhraseBook, "_save", full)
        with pytest.raises(OSError, match="no space"):  # its thread writes it in the log
            bench.does(lambda: bench.service.save_phrase("Oi, Rubi"))
    recording = bench.snapshot.recording
    assert (bench.snapshot.phrases, recording.phase, recording.unsaved) == ((), "complete", True)

    bench.does(lambda: bench.service.save_phrase("Oi, Rubi"))
    assert [phrase.name for phrase in bench.snapshot.phrases] == ["Oi, Rubi"]
    assert bench.snapshot.recording.phase == "closed"
    assert bench.told(SetActivity)[-1] == SetActivity("off")


def test_giving_up_a_recording_closes_the_microphone(bench: ServiceBench) -> None:
    bench.does(bench.service.record_phrase)
    bench.tells(Stage("ready"))
    bench.does(bench.service.cancel_recording)

    assert bench.told(Enroll)[-1].action == "cancel"  # type: ignore[attr-defined]
    assert bench.told(SetActivity)[-1] == SetActivity("off")


def test_it_speaks_while_its_hearing_is_still_on_its_way(bench: ServiceBench) -> None:
    bench.installed.clear()
    bench.halfway = True
    bench.does(bench.service.start, bench.service.install_models)
    assert bench.snapshot.models.missing == ("stt-quality",)
    assert bench.snapshot.models.progress is not None

    bench.does(lambda: bench.service.say("Oi! Eu sou a Rubi."))
    assert not bench.told(Say)
    bench.tells(Stage("missing", packs=("stt-quality",), can=("hear", "speak")))
    assert bench.told(Say)[0].text == "Oi! Eu sou a Rubi."  # type: ignore[attr-defined]

    bench.does(bench.service.record_phrase)
    assert bench.snapshot.recording.phase == "listening"
    bench.tells(Stage("missing", packs=("stt-quality",), can=("hear",)))
    assert len(bench.told(Enroll)) == 1  # the take that is being recorded goes on


def test_words_that_could_not_be_said_are_not_said_much_later(bench: ServiceBench) -> None:
    bench.installed.discard("voice-pt")
    bench.does(lambda: bench.service.say("Oi!"))
    bench.tells(Stage("missing", packs=("voice-pt",), can=("hear",)), Stage("ready"))

    assert not bench.told(Say)


def test_the_names_are_said_as_the_person_taught_it(bench: ServiceBench) -> None:
    live = replace(bench.settings.live, name="Mate", name_said="Meit", person_said="Djoana")
    bench.settings = replace(bench.settings, live=live, assistant=replace(bench.settings.assistant, user_name="Joana"))
    bench.does(bench.service.apply_settings, lambda: bench.service.try_voice("person"))
    bench.tells(Stage("ready"))

    configured = bench.told(Configure)[-1]
    assert isinstance(configured, Configure)
    assert configured.names == (SpokenName("Mate", "Meit"), SpokenName("Joana", "Djoana"))
    assert "Joana" in "".join(say.text for say in bench.told(Say))  # type: ignore[attr-defined]


def test_without_a_name_for_the_person_the_companion_says_its_own(bench: ServiceBench) -> None:
    bench.does(lambda: bench.service.try_voice("person"))
    bench.tells(Stage("ready"))
    assert bench.snapshot.name in "".join(say.text for say in bench.told(Say))  # type: ignore[attr-defined]


def test_the_voice_is_tried_once_the_engine_is_ready(bench: ServiceBench) -> None:
    bench.does(lambda: bench.service.try_microphone(True), bench.service.try_voice)
    assert not bench.told(Say)

    bench.tells(Stage("ready"))
    assert bench.snapshot.name in "".join(say.text for say in bench.told(Say))  # type: ignore[attr-defined]
    assert bench.told(EchoProbe)

    bench.tells(EchoProbeResult(True, 24.0))
    assert bench.snapshot.echo == "removed"
    bench.tells(EchoProbeResult(True, 5.0))
    assert bench.snapshot.echo == "left"
    bench.tells(EchoProbeResult(False, 0.0))
    assert bench.snapshot.echo == "none"

    bench.does(lambda: bench.service.try_microphone(False))
    assert bench.told(SetActivity)[-1] == SetActivity("off")


def test_the_devices_are_shown(bench: ServiceBench) -> None:
    bench.does(bench.service.find_devices)
    found = DevicesFound(("Mic",), ("Speakers",), "Mic", "Speakers")
    bench.tells(found)

    assert bench.snapshot.devices == found


def test_the_talker_knows_the_day_and_the_hour(bench: ServiceBench) -> None:
    bench.does(bench.service.talk)
    bench.tells(Stage("ready"))
    assert "Today is Wednesday, 2026-12-23." in bench.children[-1].brief

    bench.does(lambda: bench.service.write("Que horas são?"))
    assert bench.children[-1].asked[-1] == "[go 09:05] Que horas são?"


def test_a_new_name_starts_another_talker_at_the_next_answer(bench: ServiceBench) -> None:
    bench.does(bench.service.talk)
    bench.tells(Stage("ready"))
    assert f"You are {bench.snapshot.name}" in bench.children[-1].brief

    bench.settings = replace(bench.settings, live=LiveSettings(name="Pipoca"))
    bench.does(bench.service.apply_settings)
    bench.tells(TurnEnded(1, "Oi?", 1.0, 2.0))
    assert len(bench.children) == 2
    assert "You are Pipoca" in bench.children[-1].brief


def test_a_change_on_screen_reaches_the_talker_with_the_next_answer(bench: ServiceBench) -> None:
    bench.does(bench.service.talk)
    bench.tells(Stage("ready"))
    bench.settings = replace(bench.settings, live=replace(bench.settings.live, volume=0.4))
    bench.does(bench.service.apply_settings)
    bench.tells(TurnEnded(1, "Oi?", 1.0, 2.0))
    assert len(bench.children) == 1
    assert "[settings] live.volume = 40" in bench.children[-1].asked[-1]


# --- the dictation ------------------------------------------------------------------------------


@pytest.fixture
def light(make: Make) -> ServiceBench:
    """The person dictates through the light engine."""
    bench = make(LiveSettings())
    bench.settings = replace(bench.settings, engine_mode="light")
    return bench


def loaded(bench: ServiceBench) -> tuple[str, str]:
    """The models that have to be in memory now."""
    config = bench.told(Configure)[-1]
    assert isinstance(config, Configure)
    return config.stt_pack, config.voice_pack


def test_a_dictation_needs_no_voice(bench: ServiceBench) -> None:
    news: list[DictationNews] = []
    bench.service.subscribe_dictation(news.append)
    number = bench.service.dictate()
    bench.queue.run()
    assert loaded(bench) == ("stt-quality", "")
    assert bench.told(Dictate) == [Dictate(number, "start")]
    assert bench.snapshot.dictation.phase == "opening"
    assert (bench.snapshot.calls, bench.snapshot.view.phase, bench.children) == (0, "off", [])

    bench.tells(DictationOpened(number), DictationText(number, "please write", 6))
    assert bench.snapshot.dictation == DictationView("listening", "please write", 6)

    bench.does(lambda: bench.service.finish_dictation(number))
    ended = DictationEnded(number, "Please write to them.", 3.0)
    bench.tells(ended)
    assert news == [DictationOpened(number), ended]
    assert bench.snapshot.dictation == DictationView()

    bench.passes(KEEP_S / 2)
    assert not bench.engine.ended
    bench.passes(KEEP_S)
    assert bench.engine.ended


def test_the_light_engine_waits_for_the_keys_with_only_its_ears(light: ServiceBench) -> None:
    light.does(light.service.start)
    assert loaded(light) == ("", "")

    number = light.service.dictate()
    light.queue.run()
    assert loaded(light) == ("stt-quality", "")
    light.tells(DictationOpened(number), DictationEnded(number, "", 1.0))

    light.does(light.service.talk)
    assert loaded(light) == ("stt-quality", "voice-pt")
    light.does(light.service.talk)

    light.passes(1)
    light.passes(KEEP_S + 1)
    assert loaded(light) == ("", "")
    assert len(light.engines) == 1
    assert not light.engine.ended

    light.settings = replace(light.settings, engine_mode="wsl2")
    light.does(light.service.apply_settings)
    assert light.engine.ended


def test_nobody_there_costs_almost_nothing(light: ServiceBench) -> None:
    light.does(light.service.start)
    assert light.queue.waits[-1] == IDLE_TICK_S

    light.does(lambda: light.service.finish_dictation(light.service.dictate()))
    assert light.queue.waits[-1] == TICK_S


def test_a_dictation_without_its_model_asks_for_it(light: ServiceBench) -> None:
    light.installed.discard("stt-quality")
    news: list[DictationNews] = []
    light.service.subscribe_dictation(news.append)
    light.does(light.service.start)
    assert loaded(light) == ("", "")

    number = light.service.dictate()
    light.queue.run()
    assert news == [DictationLost(number, "models")]
    assert light.snapshot.calls == 1  # the companion comes and offers to bring it
    assert light.snapshot.models.missing == ("stt-quality",)


def test_without_any_model_nothing_waits_for_the_keys(light: ServiceBench) -> None:
    light.installed.clear()
    light.does(light.service.start)
    assert light.engines == []

    light.does(light.service.install_models)
    assert loaded(light) == ("", "")


def test_a_dictation_in_another_language_than_the_conversation(light: ServiceBench) -> None:
    light.installed.add("stt-zh")
    light.settings = replace(light.settings, live=LiveSettings(language="zh"), dictation_language="pt")
    light.does(light.service.start, light.service.talk)
    assert light.snapshot.models.packs == ("core", "voice", "stt-zh", "stt-quality")
    assert loaded(light) == ("stt-zh", "voice")

    number = light.service.dictate()
    light.queue.run()
    assert loaded(light) == ("stt-quality", "voice")

    light.tells(DictationEnded(number, "Olá.", 1.0))
    light.passes(1)
    assert loaded(light) == ("stt-zh", "voice")


def test_an_engine_that_ends_in_the_middle_of_a_dictation(light: ServiceBench) -> None:
    news: list[DictationNews] = []
    light.service.subscribe_dictation(news.append)
    number = light.service.dictate()
    light.queue.run()
    light.tells(DictationOpened(number), DictationText(number, "please write", 6))
    light.loses_the_engine()

    assert news[-1] == DictationLost(number, "engine", "it ended by itself", "please write")
    assert light.snapshot.dictation == DictationView()


def test_an_engine_that_cannot_start_says_so_at_once(light: ServiceBench) -> None:
    news: list[DictationNews] = []
    light.service.subscribe_dictation(news.append)
    light.no_engine = True
    number = light.service.dictate()
    light.queue.run()

    (lost,) = news
    assert isinstance(lost, DictationLost)
    assert (lost.dictation, lost.why) == (number, "engine")
    assert light.snapshot.dictation == DictationView()

    light.no_engine = False
    light.service.dictate()
    light.queue.run()
    assert light.snapshot.dictation.phase == "opening"


def test_a_model_that_did_not_load_is_tried_again(light: ServiceBench) -> None:
    number = light.service.dictate()
    light.queue.run()
    light.tells(Stage("failed", "not enough memory", can=("hear",)), DictationEnded(number, "", 1.0))
    tries = len(light.told(Configure))

    light.does(lambda: light.service.finish_dictation(light.service.dictate()))
    assert len(light.told(Configure)) == tries + 1
    light.tells(Stage("ready"))
    light.does(lambda: light.service.finish_dictation(light.service.dictate()))
    assert len(light.told(Configure)) == tries + 1


def test_it_ends_everything_at_quit(bench: ServiceBench) -> None:
    bench.does(bench.service.talk)
    ending = threading.Thread(target=bench.service.stop)
    ending.start()
    bench.queue.run()
    ending.join(5)

    assert bench.engine.ended
    assert not ending.is_alive()


def test_a_listener_gets_the_present_first_and_may_leave(bench: ServiceBench) -> None:
    seen: list[LiveSnapshot] = []
    leave = bench.service.subscribe(seen.append)
    assert seen == [bench.snapshot]

    bench.does(bench.service.talk)
    count = len(seen)
    assert count > 1
    leave()
    bench.does(bench.service.talk)
    assert len(seen) == count


@pytest.mark.parametrize("asked", [True, False])
def test_a_new_name_it_was_asked_for_waits_for_the_end_of_what_it_is_saying(
    bench: ServiceBench, monkeypatch: pytest.MonkeyPatch, asked: bool
) -> None:
    replying = [True]
    monkeypatch.setattr(Conversation, "answering", property(lambda _: replying[0]))
    bench.does(bench.service.talk)
    bench.tells(Stage("ready"))

    live = replace(bench.settings.live, name="Pipoca")
    bench.settings = replace(bench.settings, live=live)
    if asked:
        bench.service._adjuster.applied = live
    bench.does(bench.service.start)
    bench.passes(1)
    assert bench.service._talker.running is asked

    replying[0] = False
    bench.passes(1)
    assert not bench.service._talker.running


def test_a_conversation_is_remembered_when_it_ends_and_the_next_start_knows_it(bench: ServiceBench) -> None:
    bench.does(bench.service.talk)
    bench.tells(Stage("ready"))
    bench.does(lambda: bench.service.write("eu gosto de chá"), bench.service.rest)
    kept = (bench.service._folder.parent / "memory.json").read_text(encoding="utf-8")
    assert "eu gosto de chá" in kept

    bench.does(bench.service.clear)
    assert "eu gosto de chá" not in (bench.service._folder.parent / "memory.json").read_text(encoding="utf-8")


def test_in_direct_talk_the_words_go_to_the_conversation_and_not_to_the_talker(
    bench: ServiceBench, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[str] = []
    monkeypatch.setattr(bench.service._claude, "titles", lambda: [("1", "Site da padaria")])
    monkeypatch.setattr(bench.service._claude, "send", lambda _id, _title, text: sent.append(text))
    bench.settings = replace(bench.settings, live=replace(bench.settings.live, claude_code=True))
    bench.does(bench.service.talk)
    bench.tells(Stage("ready"))

    bench.does(lambda: bench.service.write("fala direto com o site da padaria"))
    assert bench.snapshot.name.endswith("→ Site da padaria")
    bench.tells(TurnEnded(1, "pode publicar", 1.0, 2.0))
    assert sent == ["pode publicar"]
    assert "pode publicar" not in str(bench.children[-1].written)

    bench.does(lambda: bench.service.write("volta para a Ruby"))
    assert "→" not in bench.snapshot.name
