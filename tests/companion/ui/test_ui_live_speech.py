"""The mouth and the words of a reply follow the clock."""

from __future__ import annotations

import base64

import pytest

pytest.importorskip("PySide6")

from app.companion.ui.live.fox.acting import SHUT  # noqa: E402
from app.companion.ui.live.speech import LEAD_S, Caption, SpeechFollower, mime  # noqa: E402
from app.protocol.live import MOUTH_CHANNELS, MOUTH_RATE, SpeechEnd, SpeechEnded, SpeechTrack, WordTime  # noqa: E402

_WORDS = (WordTime(0.0, 0.4, 0, 3), WordTime(0.5, 0.9, 4, 7))
_LIPS = 0.030  # seconds they set off before they have to meet


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now

    def see(self, at: float) -> None:
        """What is drawn now shows the sound of `at`."""
        self.now = at - LEAD_S


def _track(at: float = 10.0, *, reply: int = 1, piece: int = 0, text: str = "one two") -> SpeechTrack:
    frames = bytes([255] * MOUTH_CHANNELS) * MOUTH_RATE
    return SpeechTrack(reply, piece, text, at, 1.0, _WORDS, base64.b64encode(frames).decode())


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def speech(clock: Clock) -> SpeechFollower:
    follower = SpeechFollower(clock)
    follower.add(_track())
    return follower


@pytest.mark.parametrize(("at", "moving"), [(9.9, False), (10.5, True), (11.1, False)])
def test_the_mouth_moves_only_while_the_piece_plays(
    speech: SpeechFollower, clock: Clock, at: float, moving: bool
) -> None:
    clock.see(at)
    assert speech.speaking is moving
    assert speech.mouth() == ((1.0,) * 6 if moving else SHUT)


def test_between_two_frames_the_lips_are_between_their_shapes(clock: Clock) -> None:
    frames = bytes([0] * MOUTH_CHANNELS + [200] * MOUTH_CHANNELS)
    speech = SpeechFollower(clock)
    speech.add(SpeechTrack(1, 0, "a", 10.0, 1.0, mouth=base64.b64encode(frames).decode()))
    clock.see(10.0 - _LIPS + 0.5 / MOUTH_RATE)
    assert speech.mouth()[5] == pytest.approx(100 / 255)
    clock.see(10.0 - _LIPS + 1.5 / MOUTH_RATE)
    assert speech.mouth()[5] == pytest.approx(100 / 255)  # the last frame closes towards nothing
    clock.see(10.5)
    assert speech.mouth() == SHUT  # no frames left


def test_what_is_slower_in_a_mouth_sets_off_earlier(clock: Clock) -> None:
    """The corners before the jaw, and the jaw before the lips that meet and the tongue."""
    speech = SpeechFollower(clock)
    speech.add(_track())
    begins: dict[int, float] = {}
    for ms in range(-100, 20):
        clock.see(10.0 + ms / 1000)
        for channel, much in enumerate(speech.mouth()):
            if much:
                begins.setdefault(channel, ms / 1000)
    opened, wide, rounded, tongue, teeth, pressed = (begins[channel] for channel in range(MOUTH_CHANNELS))
    assert wide == rounded < opened < tongue == teeth == pressed == pytest.approx(-_LIPS, abs=0.0015)
    assert wide > -0.08  # nobody may see it coming


@pytest.mark.parametrize(("at", "said"), [(9.0, 0), (10.2, 3), (10.7, 7), (30.0, 7)])
def test_the_caption_counts_the_words_that_were_said(
    speech: SpeechFollower, clock: Clock, at: float, said: int
) -> None:
    clock.see(at)
    assert speech.caption() == Caption("one two", said, 1, 0)


def test_a_piece_that_waited_for_its_sound_goes_on_from_where_it_was(speech: SpeechFollower, clock: Clock) -> None:
    clock.see(10.4)
    assert speech.caption().said == 3
    speech.add(_track(10.5))  # it was silent for half a second
    assert speech.caption().said == 3
    clock.see(11.2)
    assert speech.speaking and speech.caption().said == 7
    clock.see(11.6)
    assert not speech.speaking


@pytest.mark.parametrize("how", ["interrupted", "cancelled"])
def test_a_cut_reply_stops_at_once_and_keeps_what_was_heard(
    speech: SpeechFollower, clock: Clock, how: SpeechEnd
) -> None:
    speech.end(SpeechEnded(1, how, 10.2))
    clock.see(10.7)
    assert not speech.speaking
    assert speech.mouth() == SHUT
    assert speech.caption().said == 3


@pytest.mark.parametrize("event", [SpeechEnded(1, "finished", 10.2), SpeechEnded(9, "interrupted", 10.2)])
def test_a_finished_reply_or_another_one_cuts_nothing(speech: SpeechFollower, clock: Clock, event: SpeechEnded) -> None:
    speech.end(event)
    clock.see(10.7)
    assert speech.speaking
    assert speech.caption().said == 7


def test_a_new_reply_clears_the_one_before_and_its_cut(speech: SpeechFollower, clock: Clock) -> None:
    speech.end(SpeechEnded(1, "interrupted", 10.2))
    speech.add(_track(20.0, reply=2, text="six ten"))
    clock.see(10.5)
    assert not speech.speaking
    clock.see(20.7)
    assert speech.speaking
    assert speech.caption() == Caption("six ten", 7, 2, 0)


def test_two_pieces_play_one_after_the_other(speech: SpeechFollower, clock: Clock) -> None:
    speech.add(_track(11.5, piece=1, text="and six"))
    clock.see(10.5)
    assert speech.caption().piece == 0
    clock.see(11.2)
    assert not speech.speaking
    assert speech.caption() == Caption("one two", 7, 1, 0)
    clock.see(11.7)
    assert speech.speaking
    assert speech.caption() == Caption("and six", 3, 1, 1)


def test_forgetting_leaves_nothing(speech: SpeechFollower, clock: Clock) -> None:
    clock.see(10.5)
    speech.forget()
    assert not speech.speaking
    assert speech.mouth() == SHUT
    assert speech.caption() == Caption()


def _frames(text: str) -> list[tuple[int, ...]]:
    raw = base64.b64decode(mime(text, 0.0, 1).mouth)
    return [tuple(raw[i : i + MOUTH_CHANNELS]) for i in range(0, len(raw), MOUTH_CHANNELS)]


@pytest.mark.parametrize(
    ("letters", "channel"),
    [
        *[("mmmm", 5), ("bbbb", 5), ("pppp", 5), ("aaaa", 0), ("oooo", 2), ("uuuu", 2)],
        *[("мммм", 5), ("пппп", 5), ("аааа", 0), ("оооо", 2), ("уууу", 2)],
    ],
)
def test_a_mimed_letter_shapes_the_mouth(letters: str, channel: int) -> None:
    frame = _frames(letters)[10]
    assert frame[channel] > 180
    if channel == 5:
        assert frame[0] == 0  # closed lips


def test_a_mimed_mouth_ends_shut() -> None:
    assert max(_frames("banana")[-1]) < 16


def test_an_accented_vowel_opens_the_mouth_like_the_plain_one() -> None:
    assert _frames("áááá")[10] == _frames("aaaa")[10]


def test_the_mimed_words_keep_their_characters_and_time_grows_with_the_text() -> None:
    track = mime("hi there you", 5.0, 3, 2)
    assert (track.reply, track.piece, track.text, track.at) == (3, 2, "hi there you", 5.0)
    assert [track.text[word.first : word.last] for word in track.words] == ["hi", "there", "you"]
    assert all(a.end <= b.start for a, b in zip(track.words, track.words[1:], strict=False))
    assert track.words[-1].end < track.seconds < mime("hi there you and me", 0.0, 1).seconds


def test_a_language_of_signs_is_mimed_sign_by_sign() -> None:
    said = "你好，我是小狐狸。"
    track = mime(said, 0.0, 1)
    assert [track.text[word.first : word.last] for word in track.words] == [
        "你",
        "好，",
        "我",
        "是",
        "小",
        "狐",
        "狸。",
    ]
    assert 1.5 < track.seconds < 2.5  # about as long as somebody needs to say it
    opened = [frame[0] for frame in _frames(said)]
    assert max(opened) > 120
    assert len({frame[:3] for frame in _frames(said)}) > 12  # it does not stay as it is


def test_a_text_that_gets_longer_in_small_letters_keeps_its_words() -> None:
    track = mime("İİİ said", 0.0, 1)
    assert [track.text[word.first : word.last] for word in track.words] == ["İİİ", "said"]
