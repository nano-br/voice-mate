"""The whole engine, with an invented sound card and invented models."""

from __future__ import annotations

import threading
from dataclasses import replace

import numpy as np
import pytest

from app.protocol.live import (
    DevicesFound,
    Dictate,
    DictationEnded,
    DictationOpened,
    EchoProbe,
    EchoProbeResult,
    Enroll,
    Fault,
    Hush,
    Interrupted,
    Release,
    Say,
    SetActivity,
    SetMuted,
    ShortSaying,
    SpeechEnded,
    SpeechStarted,
    SpeechTrack,
    SpokenName,
    Stage,
    Suspected,
    Take,
    TurnEnded,
    WakePhrase,
    Woke,
)
from light.bench import CONFIG, Bench, FakeCard, FakeModels, voice


def test_it_tells_what_works_until_everything_does() -> None:
    bench = Bench().ready()
    stages = bench.of(Stage)

    assert [stage.stage for stage in stages] == ["loading", "loading", "ready"]
    assert stages[0].can == ("hear",)
    assert stages[-1].can == ("hear", "speak", "understand")


def test_missing_packs_are_named_and_nothing_is_loaded() -> None:
    bench = Bench(FakeModels(absent=("core", "voice")))
    bench.do(CONFIG)

    assert bench.of(Stage) == [Stage("missing", packs=("core", "voice"))]


def test_what_is_installed_works_while_the_rest_is_on_its_way() -> None:
    bench = Bench(FakeModels(absent=("stt-quality",)))
    bench.do(CONFIG)
    assert bench.of(Stage)[-1] == Stage("missing", packs=("stt-quality",), can=("hear", "speak"))

    bench.do(Say(1, 0, "This is my voice.", last=True))
    assert bench.play(0.5).any()
    bench.do(SetActivity("standby"), Enroll("start", "hey"))
    bench.hear(0.4, voice(0.8), 1.0)
    assert [(take.verdict, take.heard) for take in bench.of(Take)] == [("good", "")]

    bench.models.absent = ()
    bench.do(CONFIG)
    assert bench.of(Stage)[-1].stage == "ready"
    assert bench.models.spoken.count("Ok.") == 1  # the voice was not loaded again


def test_without_its_voice_it_says_nothing_later() -> None:
    bench = Bench(FakeModels(absent=("voice",)))
    bench.do(CONFIG, Say(1, 0, "This is my voice.", last=True))
    bench.models.absent = ()
    bench.do(CONFIG)

    assert bench.models.spoken == ["Ok."]


def test_only_what_is_asked_for_is_in_memory() -> None:
    ears, dictation = replace(CONFIG, stt_pack="", voice_pack=""), replace(CONFIG, voice_pack="")
    bench = Bench()
    bench.do(ears)
    assert bench.of(Stage) == [Stage("resting", can=("hear",))]

    bench.do(dictation)
    assert bench.of(Stage)[-1] == Stage("resting", can=("hear", "understand"))
    assert not bench.models.spoken

    bench.do(CONFIG)
    assert bench.of(Stage)[-1].stage == "ready"

    bench.do(ears)
    assert bench.of(Stage)[-1] == Stage("resting", can=("hear",))


def test_what_is_said_while_the_models_load_is_not_lost() -> None:
    bench = Bench(FakeModels(slow=threading.Event()))
    bench.engine.post(CONFIG)
    bench.works("hear").engine.post(SetActivity("live"))
    while bench.card.put is None:
        bench.engine.step(0.01)
    bench.hear(0.5, voice(2.0), 1.2, wait=False)
    assert bench.of(SpeechStarted) and not bench.of(TurnEnded)

    bench.models.slow.set()  # type: ignore[union-attr]
    bench.settle()
    bench.hear(0.3)
    assert [event.text for event in bench.of(TurnEnded)] == ["open the budget file please."]


def test_a_model_that_does_not_load() -> None:
    bench = Bench(FakeModels(broken="loading"))
    bench.do(CONFIG)

    assert [fault.code for fault in bench.of(Fault)] == ["model_broken"]
    assert bench.of(Stage)[-1] == Stage("failed", "OSError('not a model')", can=("hear", "speak"))

    bench.models.broken = ""  # it was downloaded again
    bench.do(CONFIG)
    assert bench.of(Stage)[-1].stage == "ready"


def test_a_turn_from_the_microphone_to_the_text() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"))
    bench.hear(0.5, voice(2.0), 1.2)

    assert [event.text for event in bench.of(TurnEnded)] == ["open the budget file please."]
    assert bench.of(TurnEnded)[0].ended - bench.of(SpeechStarted)[0].at == pytest.approx(2.0, abs=0.2)


def test_a_muted_microphone_hears_nothing() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"), SetMuted(True))
    bench.hear(0.5, voice(2.0), 1.2)

    assert not bench.of(SpeechStarted)


def test_a_clip_that_breaks_the_recognizer_does_not_end_the_conversation() -> None:
    bench = Bench(FakeModels(broken="decoding")).ready()
    bench.do(SetActivity("live"))
    bench.hear(0.5, voice(1.0), 0.4)

    assert {fault.code for fault in bench.of(Fault)} == {"recognition_failed"}

    bench.models.broken = ""
    bench.hear(7.0, voice(2.0), 1.2)
    assert [event.text for event in bench.of(TurnEnded)][-1] == "open the budget file please."


# --- speaking ----------------------------------------------------------------------------------


def test_a_reply_is_spoken_piece_by_piece() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"), Say(1, 0, "It is ready."), Say(1, 1, "Anything else?", last=True))
    sound = bench.play(3.0)

    assert [(track.piece, track.text) for track in bench.of(SpeechTrack)] == [
        (0, "It is ready."),
        (1, "Anything else?"),
    ]
    assert bench.of(SpeechEnded)[0].how == "finished"
    assert float(np.abs(sound).max()) == pytest.approx(0.1, abs=0.01)


def test_each_piece_is_said_in_its_mood() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"), Say(1, 0, "It is ready!", mood="happy"), Say(1, 1, "Except the title.", last=True))
    assert list(zip(bench.models.spoken, bench.models.moods, strict=True))[-2:] == [
        ("It is ready!", "happy"),
        ("Except the title.", ""),
    ]


def test_a_reply_prepared_in_advance_waits() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"), Say(1, 0, "It is ready.", last=True, hold=True))
    assert not bench.play(0.5).any()

    bench.do(Release(1))
    assert bench.play(0.5).any()


def test_a_reply_let_go_before_its_first_sound_is_ready_is_heard_all_the_same() -> None:
    breath = threading.Event()
    bench = Bench(FakeModels(breath=breath)).ready()
    bench.do(SetActivity("live"))
    bench.engine.post(Say(1, 0, "It is ready.", last=True, hold=True))
    bench.waits(0.1)
    assert bench.models.spoken  # the voice is at it
    bench.engine.post(Release(1))
    bench.waits(0.1)
    breath.set()
    bench.settle()
    assert bench.play(0.5).any()

    bench.do(Say(2, 0, "Another one.", last=True, hold=True))
    assert not bench.play(3.0).any()  # that one waits


def test_speaking_over_the_assistant_stops_it() -> None:
    bench = Bench(FakeModels(says=lambda audio: "wait, what about Friday?")).ready()
    long = "The meeting with the design team moved to Thursday at eleven in the morning."
    bench.do(SetActivity("live"), Say(1, 0, long, last=True))
    bench.play(1.5)
    bench.hear(voice(1.0))

    stopped = bench.of(Interrupted)
    assert [event.reply for event in stopped] == [1]
    assert long.startswith(stopped[0].heard) and 0 < len(stopped[0].heard) < len(long)
    assert [event.on for event in bench.of(Suspected)][:1] == [True]
    assert not bench.play(0.3)[4410:].any()


def test_after_an_interruption_the_rest_of_the_reply_is_not_spoken() -> None:
    bench = Bench(FakeModels(says=lambda audio: "wait, what about Friday?")).ready()
    bench.do(SetActivity("live"), Say(1, 0, "The meeting with the design team moved to Thursday."))
    bench.play(1.0)
    bench.hear(voice(1.0))
    spoken = len(bench.models.spoken)
    bench.do(Say(1, 1, "And the report is due on Friday.", last=True))

    assert len(bench.models.spoken) == spoken
    assert not bench.play(0.5)[4410:].any()


def test_what_was_being_prepared_when_it_was_hushed_is_not_heard() -> None:
    breath = threading.Event()
    bench = Bench(FakeModels(breath=breath)).ready()
    bench.do(SetActivity("live"))
    bench.engine.post(Say(1, 0, "This one is not wanted any more.", last=True))
    bench.waits(0.1)
    assert bench.models.spoken  # the voice is at it
    bench.engine.post(Hush(1))
    bench.waits(0.1)
    breath.set()
    bench.settle()

    assert not bench.play(1.0).any()
    assert not bench.of(SpeechTrack)


def test_the_beginning_of_a_piece_is_heard_while_the_rest_is_made() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"))
    pause = bench.models.pause = threading.Event()
    text = "The meeting moved to Thursday."
    bench.engine.post(Say(1, 0, text, last=True))
    bench.waits(0.1)
    lasts = 0.06 * len(text)
    assert bench.play(lasts / 2 - 0.05)[-1] == pytest.approx(0.1)
    assert not bench.play(0.3)[-441:].any()  # there is no more of it yet
    [track] = bench.of(SpeechTrack)
    assert track.seconds == pytest.approx(lasts, abs=0.001) and len(track.words) == 5  # but all of it is known
    assert not bench.of(SpeechEnded)

    pause.set()
    bench.settle()
    assert bench.play(1.5).any()
    first, again = bench.of(SpeechTrack)
    assert again.piece == first.piece and again.at == pytest.approx(first.at + 0.25, abs=0.02)
    assert [ended.how for ended in bench.of(SpeechEnded)] == ["finished"]


def test_an_interruption_leaves_the_rest_of_the_piece_unmade() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"))
    pause = bench.models.pause = threading.Event()
    bench.engine.post(Say(1, 0, "This one is not wanted any more.", last=True))
    bench.waits(0.1)
    bench.play(0.1)
    bench.engine.post(Hush(1))
    bench.waits(0.05)
    made = bench.models.halves
    pause.set()
    bench.settle()

    assert bench.models.halves == made + 1  # the one it was already at
    assert not bench.play(1.0)[4410:].any()
    assert [ended.how for ended in bench.of(SpeechEnded)] == ["cancelled"]


def test_a_voice_that_breaks_in_the_middle_does_not_leave_the_reply_open() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"))
    bench.models.broken = "speaking"
    bench.do(Say(1, 0, "Only half of this is heard.", last=True))
    bench.play(2.0)

    assert [fault.code for fault in bench.of(Fault)] == ["voice_failed"]
    assert [ended.how for ended in bench.of(SpeechEnded)] == ["finished"]


def test_after_many_silences_the_next_reply_is_still_heard() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"), Say(1, 0, "Hello.", last=True))
    bench.play(1.0)
    for number in range(1, 4):  # each of them silences whatever was being said
        bench.do(SetActivity("off"), Dictate(number, "start"), Dictate(number, "cancel"), SetActivity("live"))
    bench.do(Hush(), Say(2, 0, "Hello again.", last=True))

    assert bench.play(1.0).any()
    assert [track.reply for track in bench.of(SpeechTrack)] == [1, 2]


def test_a_check_that_breaks_the_recognizer_gives_the_voice_its_volume_back() -> None:
    bench = Bench(FakeModels(broken="decoding")).ready()
    bench.do(SetActivity("live"), Say(1, 0, "The meeting with the design team moved to Thursday at eleven.", last=True))
    bench.play(0.5)
    bench.hear(voice(0.6), 0.8)

    assert [event.on for event in bench.of(Suspected)][:2] == [True, False]


def test_hush_stops_it_and_the_next_reply_is_heard_from_its_first_sample() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"), Say(1, 0, "This one is not wanted any more.", last=True))
    bench.play(0.3)
    bench.do(Hush(1), Say(2, 0, "This one is.", last=True))
    sound = bench.play(1.2)

    assert [event.how for event in bench.of(SpeechEnded)] == ["cancelled", "finished"]
    assert abs(sound[: 44100 // 2]).max() == pytest.approx(0.1, abs=0.01)
    assert [track.reply for track in bench.of(SpeechTrack)] == [1, 2]


# --- the wake phrase ---------------------------------------------------------------------------


def _record(bench: Bench) -> WakePhrase:
    bench.do(SetActivity("standby"))
    takes: list[Take] = []
    for _ in range(3):
        bench.do(Enroll("start", "hey", tuple(take.take for take in takes)))
        bench.hear(0.4, voice(0.8), 1.0)
        takes.append(bench.of(Take)[-1])
    assert [take.verdict for take in takes] == ["good"] * 3
    return WakePhrase("hey", "Hey mate", tuple(t.take for t in takes), tuple(t.heard for t in takes), 0.38)


def test_a_phrase_is_recorded_and_then_wakes_it() -> None:
    bench = Bench(FakeModels(says=lambda audio: "hey mate")).ready()
    phrase = _record(bench)
    bench.do(replace(CONFIG, wake_phrases=(phrase,)))
    bench.hear(2.0, voice(0.8), 1.0)

    assert [event.phrase for event in bench.of(Woke)] == ["hey"]
    assert not bench.of(SpeechStarted)


def test_the_same_sound_with_other_words_does_not_wake_it() -> None:
    bench = Bench(FakeModels(says=lambda audio: "hey mate")).ready()
    phrase = _record(bench)
    bench.do(replace(CONFIG, wake_phrases=(phrase,)))
    bench.models.says = lambda audio: "see you later"
    bench.hear(2.0, voice(0.8), 1.0)

    assert not bench.of(Woke)


def test_without_a_recognizer_its_sound_is_enough() -> None:
    bench = Bench(FakeModels(says=lambda audio: "hey mate")).ready()
    phrase = _record(bench)
    bench.do(replace(CONFIG, wake_phrases=(phrase,), stt_pack=""))
    bench.hear(2.0, voice(0.8), 1.0)

    assert [event.phrase for event in bench.of(Woke)] == ["hey"]


def test_a_recording_that_is_cut_by_another_microphone_is_asked_for_again() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("standby"), Enroll("start", "hey"))
    bench.hear(0.4, voice(0.4))
    assert bench.card.microphone is not None
    bench.card.microphone.alive = False
    bench.engine._check_devices()

    assert [take.verdict for take in bench.of(Take)] == ["nothing_heard"]


def test_a_request_in_the_same_breath_as_the_phrase_is_not_lost() -> None:
    bench = Bench(FakeModels(says=lambda audio: "hey mate")).ready()
    phrase = _record(bench)
    bench.do(replace(CONFIG, wake_phrases=(phrase,)))
    bench.hear(2.0, voice(0.8), 0.3)
    assert bench.of(Woke)
    bench.models.says = lambda audio: "hey mate, open the budget file."
    bench.do(SetActivity("live"))
    bench.hear(voice(1.2), 1.4)

    assert [event.text for event in bench.of(TurnEnded)] == ["Open the budget file."]


def test_nobody_records_anything() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("standby"), Enroll("start", "hey"))
    bench.hear(8.5)

    assert [take.verdict for take in bench.of(Take)] == ["nothing_heard"]


# --- the sound card ----------------------------------------------------------------------------


def test_the_microphone_is_open_only_when_there_is_a_reason() -> None:
    bench = Bench().ready()
    assert bench.card.opened == []

    bench.do(SetActivity("standby"))
    assert bench.card.opened == ["microphone", "loopback"]
    stream = bench.card.microphone

    bench.do(SetActivity("live"))
    assert bench.card.opened == ["microphone", "loopback", "loudspeaker"]
    assert stream is not None and not stream.closed

    bench.do(SetActivity("off"))
    assert stream.closed


def test_a_microphone_in_trouble_is_told_once() -> None:
    bench = Bench(card=FakeCard(broken="microphone")).ready()
    bench.do(SetActivity("live"))
    bench.engine._open_sound()  # what happens every two seconds
    bench.settle()

    assert [fault.code for fault in bench.of(Fault)] == ["microphone_failed"]


def test_headphones_are_recognized_by_name() -> None:
    bench = Bench().ready(replace(CONFIG, output_device="USB Headset"))
    bench.do(SetActivity("live"))

    assert bench.of(DevicesFound)[-1].headphones


def test_without_a_loudspeaker_a_reply_still_ends() -> None:
    bench = Bench(card=FakeCard(broken="loudspeaker")).ready()
    bench.do(SetActivity("live"), Say(1, 0, "Hi.", last=True))
    ended = bench.until(SpeechEnded)

    assert [fault.code for fault in bench.of(Fault)] == ["speaker_failed"]
    assert ended.how == "finished"
    assert ended.at - bench.of(SpeechTrack)[0].at == pytest.approx(0.18, abs=0.03)

    bench.card.broken = ""
    bench.engine._check_devices()  # plugged again
    bench.do(Say(2, 0, "Hello.", last=True))
    assert bench.play(0.5).any()


def test_out_of_a_conversation_the_loudspeaker_opens_for_one_reply() -> None:
    bench = Bench().ready()
    bench.do(Say(1, 0, "This is my voice.", last=True))
    assert bench.card.opened == ["loudspeaker"]
    assert bench.play(1.5).any()
    assert bench.of(SpeechEnded)[0].how == "finished"

    loudspeaker = bench.card.loudspeaker
    assert loudspeaker is not None and not loudspeaker.closed
    bench.waits(0.7)
    assert loudspeaker.closed


def test_the_loudspeaker_of_a_conversation_stays_open() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"), Say(1, 0, "Hello.", last=True))
    bench.play(1.0)
    bench.waits(0.7)

    assert bench.card.loudspeaker is not None and not bench.card.loudspeaker.closed


def test_another_voice_or_name_does_not_load_the_model_again() -> None:
    bench = Bench().ready()
    mate = (SpokenName("Mate"),)
    bench.do(replace(CONFIG, voice=4, voice_speed=1.2), replace(CONFIG, voice=4, voice_speed=1.2, names=mate))

    assert bench.models.tuned == [(4, 1.2, 1.0, ()), (4, 1.2, 1.0, mate)]
    assert len([stage for stage in bench.of(Stage) if stage.stage == "ready"]) == 1


READY = replace(CONFIG, ready=(ShortSaying("Sure!", "happy"), ShortSaying("I see.", "calm")))


def test_short_sayings_are_ready_before_they_are_needed() -> None:
    bench = Bench().ready(READY)
    bench.settle()
    assert (bench.models.spoken, bench.models.moods) == (["Ok.", "Sure!", "I see."], ["", "happy", "calm"])
    assert not bench.of(SpeechTrack)  # nobody hears them yet

    bench.do(SetActivity("live"), Say(1, 0, "Sure!", mood="proud"), Say(1, 1, "At eleven.", last=True))
    assert bench.play(0.5).any()
    assert bench.models.spoken == ["Ok.", "Sure!", "I see.", "At eleven."]


def test_another_voice_rehearses_them_again() -> None:
    bench = Bench().ready(READY)
    bench.settle()
    bench.do(replace(READY, volume=0.5))
    assert bench.models.spoken == ["Ok.", "Sure!", "I see."]

    bench.do(replace(READY, voice=4))
    assert bench.models.spoken == ["Ok.", "Sure!", "I see.", "Sure!", "I see."]


def test_only_a_new_saying_is_made_when_the_list_changes() -> None:
    bench = Bench().ready(READY)
    bench.settle()
    bench.do(replace(READY, ready=(*READY.ready, ShortSaying("Well,"))))

    assert bench.models.spoken == ["Ok.", "Sure!", "I see.", "Well,"]


def test_nothing_is_rehearsed_while_somebody_speaks() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"))
    bench.hear(0.3, voice(0.6))
    bench.do(READY)
    assert bench.models.spoken == ["Ok."]  # only the warm up

    bench.hear(1.5)
    assert bench.of(TurnEnded) and bench.models.spoken == ["Ok.", "Sure!", "I see."]


def test_nothing_is_rehearsed_during_a_dictation() -> None:
    bench = Bench().ready()
    bench.do(Dictate(1, "start"), READY)
    assert bench.models.spoken == ["Ok."]

    bench.do(Dictate(1, "cancel"))
    assert bench.models.spoken == ["Ok.", "Sure!", "I see."]


def test_a_device_that_dies_is_opened_again() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"))
    assert bench.card.loudspeaker is not None
    bench.card.loudspeaker.alive = False
    bench.card.opened.clear()
    bench.engine._check_devices()

    assert bench.card.opened == ["microphone", "loopback", "loudspeaker"]


def test_what_was_said_before_the_headset_was_plugged_is_not_lost() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"))
    bench.hear(0.5, voice(3.0))
    assert not bench.of(TurnEnded)
    assert bench.card.microphone is not None
    bench.card.microphone.alive = False
    bench.engine._check_devices()

    assert [event.text for event in bench.of(TurnEnded)] == ["open the budget file please."]


def test_the_sound_of_the_computer_is_followed_again_when_it_stops() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("standby"))
    assert bench.card.loopback is not None
    bench.engine._loopback_since -= 60.0  # it worked for a minute
    bench.card.loopback.alive = False
    bench.engine._check_devices()
    assert bench.card.opened == ["microphone", "loopback"] * 2

    bench.card.loopback.alive = False  # and now at once: the microphone would be deaf every two seconds
    bench.engine._check_devices()
    bench.engine._check_devices()
    assert bench.card.opened == ["microphone", "loopback"] * 2

    bench.engine._loopback_since -= 60.0  # it is tried again after a while, and the microphone goes on
    bench.engine._check_devices()
    bench.engine._check_devices()
    assert bench.card.opened == [*["microphone", "loopback"] * 2, "loopback"]


def test_a_computer_without_a_loopback_is_told_once(caplog: pytest.LogCaptureFixture) -> None:
    bench = Bench(card=FakeCard(broken="loopback")).ready()
    bench.do(SetActivity("standby"))
    for _check in range(3):
        bench.engine._loopback_since -= 60.0
        bench.engine._check_devices()

    assert bench.card.opened == ["microphone", *["loopback"] * 4]
    assert len([line for line in caplog.messages if "loopback" in line]) == 1

    bench.card.broken = ""
    bench.engine._loopback_since -= 60.0
    bench.engine._check_devices()
    assert bench.card.loopback is not None


def test_a_reply_goes_on_in_another_loudspeaker() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("standby"), Say(1, 0, "This is the voice you have just chosen.", last=True))
    bench.play(0.3)
    assert bench.card.microphone is not None
    bench.card.microphone.alive = False
    bench.engine._check_devices()

    assert bench.card.opened.count("loudspeaker") == 2
    assert bench.play(3.0).any()
    assert [event.how for event in bench.of(SpeechEnded)] == ["finished"]


def test_a_missing_microphone_does_not_cut_what_is_being_said() -> None:
    bench = Bench(card=FakeCard(broken="microphone")).ready()
    bench.do(SetActivity("live"), Say(1, 0, "You can still write to me.", last=True))
    bench.play(0.3)
    playing = bench.card.loudspeaker
    bench.engine._check_devices()

    assert bench.card.opened.count("microphone") > bench.card.opened.count("loudspeaker") == 1
    assert playing is not None and not playing.closed


# --- the echo ----------------------------------------------------------------------------------


@pytest.mark.parametrize(("echo", "heard"), [(0.3, True), (0.0, False)])
def test_how_much_of_its_own_voice_the_microphone_hears(echo: float, heard: bool) -> None:
    bench = Bench().ready()
    bench.do(SetActivity("standby"), EchoProbe(), Say(1, 0, "This is my voice.", last=True))
    bench.hear(0.5)
    bench.echoes(voice(3.0), echo)
    bench.play(1.5)

    result = bench.of(EchoProbeResult)
    assert [found.heard for found in result] == [heard]
    assert not heard or result[0].removed_db > 10


# --- dictation ---------------------------------------------------------------------------------


def test_a_dictation_opens_the_microphone_and_closes_it() -> None:
    bench = Bench().ready()
    bench.do(Dictate(1, "start"))
    microphone = bench.card.microphone
    assert microphone is not None
    bench.hear(0.5, voice(2.0), 0.5)
    assert bench.of(DictationOpened) == [DictationOpened(1)]
    assert not microphone.closed

    bench.do(Dictate(1, "finish"))
    assert [event.text for event in bench.of(DictationEnded)] == ["open the budget file please."]
    assert microphone.closed
    assert "loudspeaker" not in bench.card.opened
    assert not bench.of(SpeechStarted)


def test_a_cancelled_dictation_leaves_nothing() -> None:
    bench = Bench().ready()
    bench.do(Dictate(1, "start"))
    bench.hear(0.5, voice(2.0))
    bench.do(Dictate(1, "cancel"))

    assert not bench.of(DictationEnded)
    assert bench.card.microphone is not None
    assert bench.card.microphone.closed


def test_the_conversation_does_not_hear_a_dictation() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"))
    bench.hear(0.5)
    bench.do(Dictate(1, "start"), SetMuted(True))  # the companion mutes the conversation meanwhile
    bench.hear(0.5, voice(2.0), 0.5)
    bench.do(Dictate(1, "finish"), SetMuted(False))
    assert [event.text for event in bench.of(DictationEnded)] == ["open the budget file please."]
    assert not bench.of(SpeechStarted)

    bench.hear(0.5, voice(2.0), 1.2)
    assert [event.text for event in bench.of(TurnEnded)] == ["open the budget file please."]


def test_a_dictation_over_a_reply_silences_it() -> None:
    bench = Bench().ready()
    bench.do(SetActivity("live"), Say(1, 0, "This is a long answer about nothing in particular.", last=True))
    bench.play(0.5)
    bench.do(Dictate(1, "start"))

    assert [event.how for event in bench.of(SpeechEnded)] == ["cancelled"]


def test_a_dictation_waits_for_the_recognizer() -> None:
    slow = threading.Event()
    bench = Bench(FakeModels(slow=slow))
    bench.engine.post(CONFIG)
    bench.works("hear")
    bench.engine.post(Dictate(1, "start"))
    bench.passes()
    bench.hear(0.5, voice(2.0), 0.5, wait=False)
    bench.engine.post(Dictate(1, "finish"))
    bench.passes()
    assert bench.card.microphone is not None
    assert bench.card.microphone.closed  # it is not needed any more
    assert not bench.of(DictationEnded)

    slow.set()
    assert bench.until(DictationEnded).text == "open the budget file please."


def test_a_new_dictation_does_not_lose_the_one_before() -> None:
    slow = threading.Event()
    bench = Bench(FakeModels(slow=slow))
    bench.engine.post(CONFIG)
    bench.works("hear")
    for number in (1, 2):
        bench.engine.post(Dictate(number, "start"))
        bench.passes()
        bench.hear(0.5, voice(2.0), 0.5, wait=False)
    bench.engine.post(Dictate(2, "finish"))
    bench.passes()
    slow.set()

    bench.until(DictationEnded, lambda event: event.dictation == 2)
    assert sorted(event.dictation for event in bench.of(DictationEnded)) == [1, 2]


def test_a_dictation_goes_on_with_another_microphone() -> None:
    bench = Bench().ready()
    bench.do(Dictate(1, "start"))
    bench.hear(0.5, voice(2.0), 0.5)
    assert bench.card.microphone is not None
    bench.card.microphone.alive = False
    bench.waits(2.2)
    assert bench.card.opened.count("microphone") == 2

    bench.hear(0.3, voice(2.0), 0.5)
    bench.do(Dictate(1, "finish"))
    assert bench.of(DictationEnded)[0].seconds == pytest.approx(5.8, abs=0.3)


def test_a_microphone_that_died_does_not_keep_a_dictation_open() -> None:
    bench = Bench().ready()
    bench.do(Dictate(1, "start"))
    bench.hear(0.5, voice(2.0))
    bench.do(Dictate(1, "finish"))  # in the middle of a word, and nothing else comes
    assert not bench.of(DictationEnded)

    bench.waits(1.2)
    assert [event.text for event in bench.of(DictationEnded)] == ["open the budget file please."]


def test_a_dictation_without_a_microphone_says_why() -> None:
    bench = Bench(card=FakeCard(broken="microphone")).ready()
    bench.do(Dictate(1, "start"))
    assert [fault.code for fault in bench.of(Fault)] == ["microphone_failed"]
    bench.do(Dictate(1, "cancel"), Dictate(2, "start"))
    assert len(bench.of(Fault)) == 2


@pytest.mark.parametrize("broken", ["loading", "decoding"])
def test_a_dictation_that_cannot_be_read_ends_anyway(broken: str) -> None:
    slow = threading.Event()
    bench = Bench(FakeModels(slow=slow, broken=broken))
    bench.engine.post(CONFIG)
    bench.works("hear")
    bench.engine.post(Dictate(1, "start"))
    bench.passes()
    bench.hear(0.5, voice(2.0), 0.5, wait=False)
    slow.set()
    bench.settle()
    bench.do(Dictate(1, "finish"))

    assert [event.text for event in bench.of(DictationEnded)] == [""]
    assert bench.of(Fault)[0].code == ("model_broken" if broken == "loading" else "recognition_failed")
    assert bench.card.microphone is not None
    assert bench.card.microphone.closed


def test_who_dictates_learns_that_the_recognizer_broke_before_the_dictation_ends() -> None:
    slow = threading.Event()
    bench = Bench(FakeModels(slow=slow, broken="loading"))
    bench.engine.post(CONFIG)
    bench.works("hear")
    bench.engine.post(Dictate(1, "start"))
    bench.passes()
    bench.hear(0.5, voice(2.0), 0.5, wait=False)
    bench.engine.post(Dictate(1, "finish"))
    slow.set()
    bench.settle()

    told = [event for event in bench.sent if isinstance(event, (Stage, DictationEnded))]
    failed = [isinstance(event, Stage) and event.stage == "failed" for event in told]
    assert failed.index(True) < [isinstance(event, DictationEnded) for event in told].index(True)


def test_a_dictation_after_the_recognizer_broke_ends_too() -> None:
    bench = Bench(FakeModels(broken="loading"))
    bench.do(CONFIG, Dictate(1, "start"))
    bench.hear(0.5, voice(2.0), 0.5)
    bench.do(Dictate(1, "finish"))

    assert [event.text for event in bench.of(DictationEnded)] == [""]
