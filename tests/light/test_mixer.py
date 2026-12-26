"""The queue in front of the loudspeaker: order, pauses, lowering, cutting and what was heard."""

from __future__ import annotations

import numpy as np
import pytest

from app.light.audio.resample import Audio
from app.light.speaking.lipsync import Speech
from app.light.speaking.mixer import LOWERED, Clip, SpeechMixer
from app.light.speaking.synthesizer import VOICE_RATE
from app.protocol.live import WordTime

BLOCK = VOICE_RATE // 100


def clip(reply: int, piece: int, text: str, seconds: float = 1.0, last: bool = False) -> tuple[Clip, Audio]:
    """With a constant sound of 1.0, its words evenly spread."""
    words, at = [], 0
    pace = seconds / len(text.split())
    for index, word in enumerate(text.split()):
        words.append(WordTime(index * pace, (index + 1) * pace, at, at + len(word)))
        at += len(word) + 1
    speech = Speech(np.zeros((0, 6), np.uint8), tuple(words))
    return Clip(reply, piece, text, speech, seconds, last), np.ones(int(seconds * VOICE_RATE), np.float32)


def play(mixer: SpeechMixer, seconds: float) -> Audio:
    return np.concatenate([mixer.read(BLOCK) for _ in range(round(seconds * 100))])


def test_pieces_play_in_order_with_a_breath_between_them() -> None:
    mixer = SpeechMixer()
    mixer.add(*clip(1, 0, "First sentence."))
    mixer.add(*clip(1, 1, "Second one.", last=True))
    sound = play(mixer, 3.0)

    news = mixer.news()
    assert [(n.kind, n.clip.piece if n.clip else None) for n in news] == [
        ("began", 0),
        ("began", 1),
        ("finished", None),
    ]
    assert news[0].position == 0
    assert news[1].position / VOICE_RATE == pytest.approx(1.26, abs=0.001)
    assert sound[int(1.1 * VOICE_RATE)] == 0
    assert mixer.playing() is None


def test_a_piece_that_arrives_late_continues_the_same_reply() -> None:
    mixer = SpeechMixer()
    mixer.add(*clip(1, 0, "First."))
    play(mixer, 2.0)
    assert mixer.playing() is not None  # still its turn, although nothing sounds
    mixer.add(*clip(1, 1, "Late.", last=True))
    play(mixer, 1.5)

    assert [n.kind for n in mixer.news()] == ["began", "began", "finished"]


def test_a_held_reply_waits_for_its_release() -> None:
    mixer = SpeechMixer()
    mixer.add(*clip(1, 0, "Prepared answer.", last=True), hold=True)
    assert not play(mixer, 0.5).any()
    assert mixer.playing() is None
    mixer.release(1)
    assert play(mixer, 0.5).any()


def test_a_newer_reply_replaces_a_held_one_and_old_pieces_are_refused() -> None:
    mixer = SpeechMixer()
    mixer.add(*clip(1, 0, "Old guess."), hold=True)
    mixer.add(*clip(2, 0, "New answer."))
    assert mixer.add(*clip(1, 1, "Old guess, continued.", last=True)) is False
    play(mixer, 0.1)
    assert [n.reply for n in mixer.news()] == [2]


def test_lowering_is_smooth_and_can_be_undone() -> None:
    mixer = SpeechMixer()
    mixer.add(*clip(1, 0, "A long sentence here.", seconds=3.0, last=True))
    play(mixer, 0.5)
    mixer.lower(True)
    down = play(mixer, 0.3)
    assert down[-1] == pytest.approx(LOWERED)
    assert np.abs(np.diff(down)).max() < 0.001
    mixer.lower(False)
    assert play(mixer, 0.3)[-1] == pytest.approx(1.0)


def test_cutting_tells_what_was_heard_and_fades_out() -> None:
    mixer = SpeechMixer()
    mixer.add(*clip(3, 0, "I moved the meeting."))
    mixer.add(*clip(3, 1, "It is on Friday at ten now.", seconds=1.4, last=True))
    play(mixer, 1.26 + 0.65)  # "It is on" and the beginning of "Friday"

    assert mixer.cut() == (3, "I moved the meeting. It is on")
    tail = play(mixer, 0.2)
    assert np.abs(np.diff(tail)).max() < 0.002
    assert tail[int(0.06 * VOICE_RATE) :].max() == 0
    assert mixer.playing() is None
    assert not mixer.busy


def test_the_reply_after_an_interruption_starts_at_full_volume() -> None:
    mixer = SpeechMixer()
    mixer.add(*clip(1, 0, "Something long to say.", seconds=3.0))
    play(mixer, 1.0)
    mixer.lower(True)
    play(mixer, 0.2)
    mixer.cut()
    play(mixer, 0.2)
    mixer.add(*clip(2, 0, "Sure.", last=True))
    assert play(mixer, 0.2)[-1] == pytest.approx(1.0)


def test_playing_tells_how_much_is_left_and_if_it_asks_something() -> None:
    mixer = SpeechMixer()
    mixer.add(*clip(1, 0, "Done.", seconds=1.0))
    mixer.add(*clip(1, 1, "Shall I send it?", seconds=1.0, last=True))
    play(mixer, 0.5)

    now = mixer.playing()
    assert now is not None
    assert now.remaining == pytest.approx(1.5, abs=0.02)
    assert now.asks
    assert "send it" in now.text
    assert mixer.ahead() == pytest.approx(1.5, abs=0.02)


# --- a piece whose sound is still being made -------------------------------------------------------


def _bit(seconds: float) -> Audio:
    return np.ones(int(seconds * VOICE_RATE), np.float32)


def test_a_piece_grows_while_it_is_heard() -> None:
    mixer = SpeechMixer()
    piece, _ = clip(1, 0, "It is on Friday at ten.", seconds=1.2, last=True)
    mixer.add(piece, _bit(0.5), whole=False)
    play(mixer, 0.4)
    mixer.add(piece, _bit(0.7), whole=False)
    mixer.add(piece, _bit(0.0))
    sound = play(mixer, 1.0)

    assert sound[: int(0.79 * VOICE_RATE)] == pytest.approx(1.0)  # without a seam
    began, finished = mixer.news()
    assert (began.position, finished.position) == (0, pytest.approx(1.2 * VOICE_RATE, abs=2))


def test_a_piece_that_waits_for_its_sound_goes_silent_and_on_without_a_click() -> None:
    mixer = SpeechMixer()
    piece, _ = clip(1, 0, "It is on Friday at ten.", last=True)
    mixer.add(piece, _bit(0.5), whole=False)
    first = play(mixer, 0.8)
    mixer.add(piece, _bit(0.5))
    second = play(mixer, 0.8)

    sound = np.concatenate([first, second])
    assert not sound[int(0.5 * VOICE_RATE) : int(0.8 * VOICE_RATE)].any()
    assert np.abs(np.diff(sound[: int(1.2 * VOICE_RATE)])).max() < 0.01
    news = mixer.news()
    assert [n.kind for n in news] == ["began", "began", "finished"]
    # As if it had begun later: a face goes on from the middle of the words.
    assert news[1].position / VOICE_RATE == pytest.approx(0.3)
    assert news[1].clip is news[0].clip
    assert news[2].position / VOICE_RATE == pytest.approx(1.3)


def test_the_end_of_a_piece_may_be_told_after_all_of_it_was_heard() -> None:
    mixer = SpeechMixer()
    piece, _ = clip(1, 0, "Done.", seconds=0.5)
    mixer.add(piece, _bit(0.5), whole=False)
    play(mixer, 0.7)
    assert mixer.playing() is not None  # it may still go on
    mixer.add(piece, _bit(0.0))
    mixer.add(*clip(1, 1, "And this too.", seconds=0.5, last=True))
    assert play(mixer, 1.0).any()
    assert [n.clip.piece if n.clip else None for n in mixer.news()] == [0, 1, None]


def test_the_piece_that_follows_ends_the_one_before() -> None:
    mixer = SpeechMixer()
    mixer.add(clip(1, 0, "Done.", seconds=0.5)[0], _bit(0.5), whole=False)
    mixer.add(*clip(1, 1, "And this too.", seconds=0.5, last=True))
    play(mixer, 1.5)
    assert [n.clip.piece if n.clip else None for n in mixer.news()] == [0, 1, None]


def test_a_piece_without_a_sound_yet_waits_for_it() -> None:
    mixer = SpeechMixer()
    piece, _ = clip(1, 0, "Late.", seconds=0.5, last=True)
    mixer.add(piece, _bit(0.0), whole=False)
    assert not play(mixer, 0.2).any()
    mixer.add(piece, _bit(0.5))
    assert play(mixer, 0.2).any()
    play(mixer, 0.5)
    assert [n.kind for n in mixer.news()] == ["began", "finished"]


def test_what_is_planned_is_left_and_only_what_is_made_is_ahead() -> None:
    mixer = SpeechMixer()
    piece, _ = clip(1, 0, "Shall I send it now?", seconds=2.0, last=True)
    mixer.add(piece, _bit(0.6), whole=False)
    play(mixer, 0.1)
    now = mixer.playing()
    assert now is not None and now.asks
    assert now.remaining == pytest.approx(1.9, abs=0.01)
    assert mixer.ahead() == pytest.approx(0.5, abs=0.01)


def test_cutting_a_growing_piece_refuses_the_rest_of_it() -> None:
    mixer = SpeechMixer()
    piece, _ = clip(1, 0, "It is on Friday at ten.", seconds=1.2, last=True)
    mixer.add(piece, _bit(0.6), whole=False)
    play(mixer, 0.45)
    assert mixer.cut() == (1, "It is")
    mixer.add(*clip(2, 0, "Sure.", last=True))
    assert mixer.add(piece, _bit(0.6)) is False
    play(mixer, 1.5)
    assert [n.reply for n in mixer.news()] == [1, 2, 2]
