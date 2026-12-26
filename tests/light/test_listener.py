"""Turns, pauses, sentences on the fly and interruptions, driven by a written script."""

from __future__ import annotations

import pytest

from app.light.audio.clip import RATE
from app.light.hearing.recognizer import Word
from app.protocol.live import Partial, Paused, Resumed, Sentence, SpeechStarted, Suspected, TurnEnded
from light.stage import Reply, Stage, say

# --- one turn ----------------------------------------------------------------------------------


def test_a_sentence_becomes_one_turn() -> None:
    stage = Stage(say("open the budget file please.", 1.0)).run(5.0)

    assert [event.turn for event in stage.of(SpeechStarted)] == [1]
    ended = stage.of(TurnEnded)
    assert [event.text for event in ended] == ["open the budget file please."]
    assert ended[0].started == pytest.approx(1.0, abs=0.05)
    assert ended[0].ended == pytest.approx(2.5, abs=0.06)


def test_the_answer_may_start_soon_after_a_finished_sentence() -> None:
    stage = Stage(say("open the budget file please.", 1.0)).run(5.0)

    assert stage.when(TurnEnded)[0] - 2.5 == pytest.approx(0.7, abs=0.08)


def test_the_pause_is_told_before_the_turn_ends_so_the_answer_can_be_prepared() -> None:
    stage = Stage(say("open the budget file please.", 1.0)).run(5.0)

    paused = stage.of(Paused)
    assert [event.text for event in paused] == ["open the budget file please."]
    assert stage.when(Paused)[0] < stage.when(TurnEnded)[0] - 0.05


def test_a_breath_between_two_words_is_read_but_not_told() -> None:
    script = [*say("open the budget", 1.0, 0.2), *say("file please.", 1.76)]  # 0.15 s of silence between them
    stage = Stage(script, decode_seconds=0.02).run(5.0)

    assert stage.jobs[0].kind == "pause"
    assert stage.jobs[0].end < 1.8 * RATE
    assert [event.text for event in stage.of(Paused)] == ["open the budget file please."]
    assert stage.of(Resumed) == []


def test_a_decode_that_comes_late_does_not_bring_old_words_back() -> None:
    slow = Stage(say("please open the budget file for me today.", 1.0))
    slow.decode_of = {"rolling": 0.6, "pause": 0.05}
    slow.run(6.0)

    assert [event.text for event in slow.of(TurnEnded)] == ["please open the budget file for me today."]
    lengths = [len(event.text) for event in slow.of(Partial)]
    assert lengths == sorted(lengths)


def test_a_decode_that_breaks_does_not_take_the_words_away() -> None:
    """The decode of the pause breaks while the one that has the words is still running."""
    stage = Stage(say("open it now please", 1.0, pace=0.4), breaks="pause", decode_of={"rolling": 0.9}).run(6.0)

    assert [event.text for event in stage.of(TurnEnded)] == ["open it now"]


def test_a_connector_at_the_end_keeps_the_turn_open() -> None:
    stage = Stage(say("open the budget file and ... close the other one.", 1.0)).run(8.0)

    assert [event.text for event in stage.of(TurnEnded)] == ["open the budget file and close the other one."]
    assert len(stage.of(Resumed)) == 1


def test_a_turn_the_voice_model_calls_unfinished_waits_longer() -> None:
    script = say("open the budget file.", 1.0)
    sure = Stage(script).run(6.0)
    unsure = Stage(script, finished=lambda text: 0.1).run(6.0)

    assert unsure.when(TurnEnded)[0] - sure.when(TurnEnded)[0] > 0.5


def test_a_slow_decoder_never_ends_the_turn_before_its_text_is_known() -> None:
    stage = Stage(say("open the budget file please.", 1.0), decode_seconds=1.5).run(8.0)

    assert [event.text for event in stage.of(TurnEnded)] == ["open the budget file please."]


def test_noise_opens_nothing_that_the_assistant_would_answer() -> None:
    stage = Stage([], noise=[(1.0, 1.06), (3.0, 3.6)]).run(6.0)

    assert [event.text for event in stage.of(TurnEnded)] == [""]
    assert len(stage.of(SpeechStarted)) == 1  # the longer one only
    assert stage.of(Partial) == []


# --- while the person speaks -------------------------------------------------------------------


def test_finished_sentences_leave_while_the_person_is_still_talking() -> None:
    text = "I need the numbers of last month. Put them in a table. Then send everything to the team today."
    stage = Stage(say(text, 1.0)).run(12.0)

    told = [event.text for event in stage.of(Sentence)]
    assert told == ["I need the numbers of last month.", "Put them in a table."]
    assert [event.index for event in stage.of(Sentence)] == [0, 1]
    assert max(stage.when(Sentence)) < stage.when(Paused)[0]
    assert [event.text for event in stage.of(TurnEnded)] == [text]


def test_a_sentence_is_not_told_before_two_decodes_agree() -> None:
    seen: list[int] = []

    def hears(words: list[Word]) -> list[Word]:
        """The first time the sentence is complete, the model gets a word wrong."""
        if len(words) >= 4 and not seen:
            seen.append(1)
            return [Word("nine." if w.text == "five." else w.text, w.start, w.end) for w in words]
        return words

    stage = Stage(say("we meet at five. bring the slides and the printed copies too.", 1.0), hears=hears).run(9.0)

    assert [event.text for event in stage.of(Sentence)] == ["we meet at five."]


def test_partials_grow_and_their_stable_part_never_changes() -> None:
    text = "I need the numbers of last month. Put them in a table. Then send everything to the team today."
    stage = Stage(say(text, 1.0)).run(12.0)

    partials = stage.of(Partial)
    assert len(partials) >= 6
    for before, after in zip(partials, partials[1:], strict=False):
        assert after.text.startswith(before.text[: before.stable])
        assert after.stable >= before.stable


def test_a_long_speech_is_cut_so_that_decoding_it_stays_cheap() -> None:
    text = " ".join(f"this is the sentence number {number} of my story." for number in range(12))
    stage = Stage(say(text, 1.0)).run(50.0)

    assert [event.text for event in stage.of(TurnEnded)] == [text]
    assert max(job.end - job.start for job in stage.jobs) / 16000 < 13
    assert len(stage.of(Sentence)) == 11


def test_a_long_speech_without_punctuation_is_cut_at_a_breath_and_loses_no_word() -> None:
    text = " ".join(f"word{number}" for number in range(90))
    spoken = say(text, 1.0)
    breath = [
        Word(w.text, w.start + 0.4 * (index // 20), w.end + 0.4 * (index // 20)) for index, w in enumerate(spoken)
    ]
    stage = Stage(breath).run(40.0)

    assert [event.text for event in stage.of(TurnEnded)] == [text]
    assert max(job.end - job.start for job in stage.jobs) / 16000 < 17


def test_speech_the_recognizer_leaves_out_is_read_before_the_turn_ends() -> None:
    def forgetful(words: list[Word]) -> list[Word]:
        """What comes after the pause is heard only in a clip that begins with it."""
        return words[:6] if words and words[0].text == "please" else words

    stage = Stage(say("please write to the team and ... call them today.", 1.0), hears=forgetful).run(9.0)

    assert [event.text for event in stage.of(TurnEnded)] == ["please write to the team and call them today."]


# --- the person's own rhythm --------------------------------------------------------------------


def test_someone_who_goes_on_after_being_cut_gets_more_time() -> None:
    script = say("open the budget file.", 1.0) + say("and the other one.", 3.4) + say("close the window.", 9.0)
    stage = Stage(script).run(14.0)

    ends = stage.when(TurnEnded)
    assert len(ends) == 3
    first, last = ends[0] - 2.2, ends[2] - 9.9
    assert last - first == pytest.approx(0.18, abs=0.07)


# --- while the assistant speaks ------------------------------------------------------------------

REPLY = "The budget of last month closed with a small surplus because the travel costs were lower."


def test_real_words_interrupt_and_open_the_next_turn_with_their_first_word() -> None:
    stage = Stage(say("no I meant the other month please.", 3.0), [Reply(1.0, 9.0, REPLY)]).run(8.0)

    assert stage.cut_at is not None
    assert stage.cut_at - 3.0 < 0.95
    assert [event.on for event in stage.of(Suspected)][:1] == [True]
    assert [event.text for event in stage.of(TurnEnded)] == ["no I meant the other month please."]


def test_a_stop_word_alone_is_enough() -> None:
    stage = Stage(say("stop.", 3.0, pace=0.5), [Reply(1.0, 9.0, REPLY)]).run(8.0)

    assert stage.cut_at is not None
    assert stage.cut_at - 3.0 < 0.85


def test_listening_noises_do_not_interrupt() -> None:
    stage = Stage(say("uhum", 3.0, pace=0.4) + say("right right", 5.0), [Reply(1.0, 9.0, REPLY)]).run(8.0)

    assert stage.cut_at is None
    assert [event.on for event in stage.of(Suspected)] == [True, False, True, False]
    assert stage.of(TurnEnded) == []


def test_its_own_echo_does_not_interrupt() -> None:
    stage = Stage(say("last month closed with a small surplus", 3.0), [Reply(1.0, 9.0, REPLY)]).run(8.0)

    assert stage.cut_at is None
    assert stage.of(TurnEnded) == []


@pytest.mark.parametrize(
    ("said", "language", "reply", "stops"),
    [
        ("no the budget for March", "en", "No, the budget for March is closed.", False),
        ("para abrir o arquivo", "pt", "Para abrir o arquivo, clique em cima dele.", False),
        ("no no", "en", "No, the budget for March is closed.", True),
        ("não para", "pt", "Para abrir o arquivo você não precisa de senha.", True),
        ("para", "pt", "Para abrir o arquivo, clique em cima dele.", True),
    ],
)
def test_a_reply_with_a_stop_word_in_it_does_not_stop_itself(said: str, language: str, reply: str, stops: bool) -> None:
    stage = Stage(say(said, 3.0), [Reply(1.0, 9.0, reply)], language=language).run(8.0)

    assert (stage.cut_at is not None) == stops


@pytest.mark.parametrize("pace", [0.4, 0.5, 0.6])
def test_a_word_of_the_reply_alone_does_not_stop_it(pace: float) -> None:
    """Said slowly, a check may only have "para", that is also what they say to stop it."""
    reply = Reply(1.0, 12.0, "Para abrir o arquivo, clique em cima dele.")
    script = say("para abrir o arquivo clique em cima dele", 3.0, pace=pace)

    assert Stage(script, [reply], language="pt").run(10.0).cut_at is None


def test_a_suspicion_that_is_never_answered_is_given_up() -> None:
    script = say("wait what about the whole of Friday then", 3.0) + say("and what about the week after", 6.0)
    stage = Stage(script, [Reply(1.0, 20.0, REPLY)], decode_of={"check": 1000.0}).run(12.0)

    assert [event.on for event in stage.of(Suspected)][:2] == [True, False]
    told, freed = stage.when(Suspected)[:2]
    assert freed - told < 7.0


def test_a_cough_does_not_interrupt() -> None:
    stage = Stage([], [Reply(1.0, 9.0, REPLY)], noise=[(3.0, 3.5)]).run(8.0)

    assert stage.cut_at is None
    assert [event.on for event in stage.of(Suspected)] == [True, False]


def test_yes_over_the_end_of_a_question_is_the_answer() -> None:
    reply = Reply(1.0, 4.0, "Do you want me to send it now?")
    stage = Stage(say("yes.", 3.6, pace=0.35), [reply]).run(8.0)

    assert stage.cut_at is None
    assert [event.text for event in stage.of(TurnEnded)] == ["yes."]


def test_the_answer_that_begins_just_before_the_reply_ends_is_a_normal_turn() -> None:
    stage = Stage(say("send it to the whole team.", 3.9), [Reply(1.0, 4.1, "Who should get it?")]).run(9.0)

    assert [event.text for event in stage.of(TurnEnded)] == ["send it to the whole team."]
    assert [event.on for event in stage.of(Suspected)] == [True, False]  # the voice was lowered meanwhile


def test_after_mute_nothing_of_the_open_turn_comes_out() -> None:
    stage = Stage(say("open the budget file please.", 1.0)).run(2.0)
    stage.listener.reset()
    stage.words.clear()
    stage.run(6.0)

    assert stage.of(TurnEnded) == []


def test_another_microphone_hears_from_its_first_second() -> None:
    stage = Stage([], [Reply(1.0, 90.0, REPLY)], noise=[(80.0, 83.0)]).run(83.0)  # a noise that was dismissed
    stage.listener.reset()
    stage.another_microphone(say("open the budget file please.", 0.6))
    stage.run(4.0)

    assert [event.text for event in stage.of(TurnEnded)] == ["open the budget file please."]


def test_a_microphone_that_is_changed_does_not_lose_what_was_said() -> None:
    stage = Stage(say("open the budget file please and then", 1.0)).run(2.9)
    stage.listener.close()

    ended = stage.of(TurnEnded)
    assert [event.text for event in ended] == ["open the budget file please and"]
    assert ended[0].ended == pytest.approx(2.9, abs=0.05)

    stage.another_microphone(say("send it to Ana.", 0.6))
    stage.run(4.0)
    assert [event.text for event in stage.of(TurnEnded)][1:] == ["send it to Ana."]


def test_the_wake_phrase_is_not_part_of_the_request() -> None:
    stage = Stage(say("hey mate, open the budget file please.", 1.0))
    stage.listener.reset(int(0.9 * RATE), ("hey mate",))
    stage.run(5.0)

    assert [event.text for event in stage.of(TurnEnded)] == ["Open the budget file please."]
    assert not any("mate" in event.text for event in stage.of(Partial))


def test_the_wake_phrase_alone_waits_for_the_request() -> None:
    stage = Stage(say("hey mate. ... open the budget file.", 1.0))
    stage.listener.reset(int(0.9 * RATE), ("hey mate",))
    stage.run(6.0)

    assert [event.text for event in stage.of(TurnEnded)] == ["Open the budget file."]


def test_after_the_wake_phrase_nobody_said_anything() -> None:
    stage = Stage(say("hey mate.", 1.0))
    stage.listener.reset(int(0.9 * RATE), ("hey mate",))
    stage.run(6.0)

    assert [event.text for event in stage.of(TurnEnded)] == [""]
    assert stage.when(TurnEnded)[0] == pytest.approx(1.6 + 1.2, abs=0.1)


def test_a_grunt_misheard_as_two_tiny_words_does_not_interrupt() -> None:
    stage = Stage(say("e vo.", 3.0, pace=0.2), replies=[Reply(1.0, 6.0, "Here is the plan for the whole week.")])
    stage.run(6.5)

    assert stage.cut_at is None
