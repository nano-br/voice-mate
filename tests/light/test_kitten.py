"""The voice that reads sounds: what it asks its model for, and how the sound comes back in bits, without the model."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace
from typing import Any, get_args

import numpy as np
import pytest

from app.companion.live.voices import VOICES
from app.light.audio.resample import Audio
from app.light.speaking import kitten
from app.light.speaking.kitten import PEOPLE, KittenVoice, Manner, Person, score
from app.light.speaking.synthesizer import VOICE_RATE, Saying
from app.protocol.live import MOUTH_RATE, Mood, SpokenName

SYMBOLS = ";:,.!? abdefijklmnoprstuvwxyzæɐɛɔʊɪɡʃʒʧʤɲŋɾəAIOWYˈˌː\u0303"
FRAME = 600  # samples
BREATH = 9  # frames before the first word and after the last
PITCH = 200.0
SOUND_KEPT = -25.0  # the strength of the breaths


class Model:
    """Its two halves. Every sound lasts two frames divided by its speed, and the voice is one tone that turns with
    the pitch, as the real one does."""

    def __init__(self) -> None:
        self.asked: list[Mapping[str, Any]] = []
        self.made: list[Mapping[str, Any]] = []
        self.weak: tuple[int, ...] = ()  # frames

    def run(self, wanted: list[str] | None, given: Mapping[str, Any]) -> list[Any]:
        if wanted is None:
            self.made.append(given)
            return [self._sound(given[kitten._PITCH], given[kitten._STRENGTH])]
        self.asked.append(given)
        lengths = np.maximum(1, np.round(2 / given["speed"])).astype(np.int64)
        lengths[[0, -1]] = BREATH
        frames = int(lengths.sum())
        pitch, strength = np.full((1, 2 * frames), PITCH), np.zeros((1, 2 * frames))
        for breath in (slice(None, 2 * BREATH), slice(-2 * BREATH, None)):
            pitch[:, breath], strength[:, breath] = 1.0, SOUND_KEPT
        for frame in self.weak:
            strength[:, 2 * frame : 2 * frame + 2] = -5.0
        found = {
            kitten._PITCH: pitch.astype(np.float32),
            kitten._STRENGTH: strength.astype(np.float32),
            kitten._WORDS: np.zeros((1, 512, frames), np.float32),
            "durations": lengths,
        }
        return [found[name] for name in wanted]

    def _sound(self, pitch: Audio, strength: Audio) -> Audio:
        turns = np.cumsum(np.repeat(pitch[0].astype(np.float64), FRAME // 2)) / 24000
        voiced = np.repeat(strength[0] > SOUND_KEPT / 2, FRAME // 2)
        return np.asarray(0.1 * voiced * np.sin(2 * np.pi * turns), np.float32)

    @property
    def last(self) -> Mapping[str, Any]:
        return self.asked[-1]

    @property
    def frames(self) -> list[int]:
        """Of each bit, with those that are only there for the sake of the others."""
        return [given[kitten._WORDS].shape[2] for given in self.made]


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> Model:
    made = Model()
    monkeypatch.setattr(kitten, "session", lambda _part, _threads, **_options: made)
    monkeypatch.setattr(kitten, "Graph", lambda _model: SimpleNamespace(part=lambda _given, _wanted: b""))
    return made


@pytest.fixture
def voice(model: Model, tmp_path: Path) -> KittenVoice:
    (tmp_path / "kitten_tts_2_mini.onnx").write_bytes(b"")
    (tmp_path / "vocab.json").write_text(json.dumps({s: at + 20 for at, s in enumerate(SYMBOLS)}), encoding="utf-8")
    rows = np.arange(510, dtype=np.float32)[:, None] + np.zeros((510, 256), np.float32)
    names = {name for person in PEOPLE for shares in (person.sound, person.moves) for name in shares}
    for file, some in (("voices_pt.npz", names - {"sakura"}), ("voices_ja.npz", {"sakura"})):
        styles: dict[str, Any] = dict.fromkeys(some, rows)
        np.savez(tmp_path / file, **styles)
    return KittenVoice(tmp_path, 1)


def whole(saying: Saying) -> Audio:
    return np.concatenate([np.zeros(0, np.float32), *saying.sound])


# --- what is asked for each sound ------------------------------------------------------------------


def _at(read: str, manner: Manner, pitch: float = 200.0) -> tuple[Audio, Audio, Audio]:
    asked = score(list(read), manner, pitch)
    return asked.speed, asked.height, asked.strength


def test_without_a_manner_the_model_does_as_it_likes() -> None:
    speed, height, strength = _at("vosˈe?", Manner())
    assert speed == pytest.approx(np.ones(6)) and height == pytest.approx(np.ones(6))
    assert strength == pytest.approx(np.zeros(6))


def test_it_lingers_on_the_stressed_vowels_and_before_a_pause() -> None:
    speed, _, _ = _at("kˈazæ, sˈoʊ.", Manner(pace=0.9, linger=1.2, last=1.5))
    slower = dict(enumerate(0.9 / speed))
    assert slower[2] == pytest.approx(1.2)  # the "a" of "casa"
    assert slower[4] == pytest.approx(1.5)  # its last vowel, before the comma
    assert slower[9] == pytest.approx(1.2)
    assert slower[10] == pytest.approx(1.5)
    assert all(slower[at] == pytest.approx(1.0) for at in (0, 1, 3, 5, 6, 7, 8, 11))


@pytest.mark.parametrize(("mark", "lifted"), [("?", True), ("!", True), (".", False), (",", False)])
def test_what_asks_or_exclaims_goes_up_at_its_last_word(mark: str, lifted: bool) -> None:
    _, height, _ = _at(f"kˈazæ vosˈe{mark}", Manner(lift=1.1))
    assert height[2] == pytest.approx(1.0)
    assert height[10] == pytest.approx(1.1 if lifted else 1.0)


def test_the_hissing_sounds_are_softer_than_the_others() -> None:
    _, _, strength = _at("sˈoʊ", Manner(quiet=0.5, hush=1.0))
    assert strength == pytest.approx([-1.5, -0.5, -0.5, -0.5])


@pytest.mark.parametrize("pitch", [110.0, 205.0])
def test_a_wider_melody_stays_around_the_pitch_of_the_person(pitch: float) -> None:
    asked = score(list("ae"), Manner(height=1.1, melody=1.3), pitch)
    assert asked.height * pitch**asked.melody == pytest.approx(np.full(2, 1.1 * pitch), rel=1e-4)
    above = asked.height * (1.2 * pitch) ** asked.melody
    assert above == pytest.approx(np.full(2, 1.1 * pitch * 1.2**1.3), rel=1e-4)


def test_every_mood_changes_the_manner_a_little_and_none_leaves_it() -> None:
    plain = Manner(pace=0.95, melody=1.2, quiet=0.7, mellow=0.5)
    assert plain.feeling("") == plain
    manners = {mood: plain.feeling(mood) for mood in get_args(Mood)}
    assert len(set(manners.values())) == len(manners)
    for manner in manners.values():
        assert 0.8 < manner.pace / plain.pace < 1.2 and 0.9 < manner.height < 1.1 and 0.8 < manner.melody / 1.2 < 1.3
    assert manners["surprised"].height > manners["happy"].height > 1 > manners["sorry"].height
    assert manners["sorry"].quiet > plain.quiet > manners["happy"].quiet


# --- what reaches the model ------------------------------------------------------------------------


def test_a_sentence_has_its_edges_and_the_style_of_its_length(voice: KittenVoice, model: Model) -> None:
    voice.speak("Oi.", "pt")
    tokens = model.last["input_ids"][0].tolist()
    assert (tokens[0], tokens[-2:]) == (0, [10, 0])
    assert tokens[1:-2] == [SYMBOLS.index(symbol) + 20 for symbol in "ˈoɪ."]
    assert model.last["style"].shape == (1, 256)
    assert model.last["style"][0, 0] == pytest.approx(len(tokens) - 1)
    assert len(model.last["speed"]) == len(tokens)


def test_a_smaller_creature_is_asked_slower_and_played_faster(voice: KittenVoice, model: Model) -> None:
    plain = voice.speak("Oi, tudo bem?", "pt")
    speed = model.last["speed"]
    voice.tune(0, 1.0, 1.5)
    small = voice.speak("Oi, tudo bem?", "pt")
    assert model.last["speed"] == pytest.approx(speed / 1.5)
    assert small.seconds == pytest.approx(plain.seconds, rel=0.2)
    assert len(whole(small)) == pytest.approx(small.seconds * VOICE_RATE, rel=0.05)


def test_the_pace_of_the_person_and_the_mood_reach_the_model(voice: KittenVoice, model: Model) -> None:
    whole(voice.speak("Oi.", "pt"))
    voice.tune(0, 1.2, 1.0)
    whole(voice.speak("Oi.", "pt", "happy"))
    assert model.asked[1]["speed"][0] > model.asked[0]["speed"][0]
    calm, happy = (made[kitten._PITCH].max() for made in model.made)
    assert happy > 1.02 * calm


def test_where_there_is_no_voice_there_is_no_pitch_to_change(voice: KittenVoice, model: Model) -> None:
    whole(voice.speak("Oi.", "pt", "surprised"))
    pitch = model.made[0][kitten._PITCH][0]
    assert pitch[:2] == pytest.approx([1.0, 1.0])
    assert pitch.max() > PITCH


def test_the_hissing_sounds_are_asked_weaker(voice: KittenVoice, model: Model) -> None:
    speaker = VOICES["beatriz"].speaker
    voice.tune(speaker, 1.0, 1.0)
    whole(voice.speak("Oi, sapo.", "pt"))
    strength = model.made[0][kitten._STRENGTH][0]
    quiet = -PEOPLE[speaker].manner.quiet
    assert strength[strength > SOUND_KEPT / 2].max() == pytest.approx(quiet, abs=0.01)
    assert strength[strength > SOUND_KEPT / 2].min() < quiet - 0.5


@pytest.mark.parametrize("text", ["", "   ", "...", "😀"])
def test_with_nothing_to_say_the_model_is_not_even_asked(voice: KittenVoice, model: Model, text: str) -> None:
    saying = voice.speak(text, "pt")
    assert saying.seconds == 0 and not len(whole(saying)) and not saying.speech.words
    assert not model.asked


def test_a_very_long_piece_goes_in_parts_cut_at_its_marks(voice: KittenVoice, model: Model) -> None:
    sentence = "Hoje de noite a gente vai testar tudo de novo, com muita calma. "
    saying = voice.speak(sentence * 12, "pt")
    sizes = [len(asked["input_ids"][0]) for asked in model.asked]
    assert len(sizes) > 1 and max(sizes) <= 353
    ends = {SYMBOLS[int(asked["input_ids"][0][-3]) - 20] for asked in model.asked}
    assert ends <= {".", ","}
    assert len(whole(saying)) == pytest.approx(saying.seconds * VOICE_RATE, rel=0.01)
    assert len(saying.speech.words) == 12 * 13

    model.asked.clear()
    voice.speak("a" * 900, "pt")
    assert max(len(asked["input_ids"][0]) for asked in model.asked) <= 353


def test_a_name_is_said_as_the_person_taught(voice: KittenVoice, model: Model) -> None:
    voice.speak("Oi, Zoë.", "pt")
    before = model.last["input_ids"].tolist()
    voice.tune(0, 1.0, 1.0, (SpokenName("Zoë", "Zôi"),))
    voice.speak("Oi, Zoë.", "pt")
    assert model.last["input_ids"].tolist() != before


def test_every_voice_that_can_be_chosen_speaks(voice: KittenVoice, model: Model) -> None:
    speakers = {choice.speaker for choice in VOICES.values() if choice.pack == "voice-pt"}
    assert speakers == set(range(len(PEOPLE)))
    for number in speakers:
        voice.tune(number, 1.0, 1.0)
        assert len(whole(voice.speak("Oi.", "pt")))


def test_a_person_sounds_like_some_voices_and_moves_like_others() -> None:
    voices = {name: np.full((2, 256), each, np.float32) for name, each in (("one", 1.0), ("two", 3.0))}
    style = kitten._style(voices, Person(200, {"one": 0.5, "two": 0.5}, {"one": 1.0}, Manner()))
    assert style.shape == (2, 256) and style.dtype == np.float32
    assert (style[1, 0], style[1, 127], style[1, 128], style[1, 255]) == (2.0, 2.0, 1.0, 1.0)


def test_everybody_is_made_of_whole_people() -> None:
    for person in PEOPLE:
        assert sum(person.sound.values()) == pytest.approx(1) and sum(person.moves.values()) == pytest.approx(1)


# --- what comes back, and when ---------------------------------------------------------------------

LONG = "Hoje de noite a gente vai testar tudo de novo, com muita calma, e amanhã eu conto como foi para todo mundo."


def test_a_face_knows_what_will_be_said_before_there_is_any_sound(voice: KittenVoice, model: Model) -> None:
    saying = voice.speak("Oi, tudo bem?", "pt")
    assert not model.made
    words = saying.speech.words
    assert [(word.first, word.last) for word in words] == [(0, 3), (4, 8), (9, 13)]
    assert 0 <= words[0].start < words[1].start < words[2].start < saying.seconds
    assert len(saying.speech.mouth) == pytest.approx(saying.seconds * MOUTH_RATE, abs=1)
    assert len(whole(saying)) == pytest.approx(saying.seconds * VOICE_RATE, abs=0.02 * VOICE_RATE)


def test_the_breaths_around_the_words_are_left_out(voice: KittenVoice) -> None:
    audio = whole(voice.speak("Oi, tudo bem?", "pt"))
    for edge in (audio[: int(0.03 * VOICE_RATE)], audio[-int(0.03 * VOICE_RATE) :]):
        assert np.abs(edge).max() > 0.05
    assert (abs(audio[0]), abs(audio[-1])) == pytest.approx((0, 0), abs=1e-3)  # but it does not click


def test_the_bits_meet_as_if_they_had_been_said_at_once(voice: KittenVoice, model: Model) -> None:
    voice._work = 1.0  # a slow processor
    once = whole(voice.speak(LONG, "pt"))
    assert len(model.made) == 1
    voice._work = 0.0
    bits = list(voice.speak(LONG, "pt").sound)
    assert len(bits) >= 3
    joined = np.concatenate(bits)
    assert len(joined) == pytest.approx(len(once), abs=len(bits))
    least = min(len(joined), len(once))
    assert np.abs(joined[:least] - once[:least]).max() < 0.02  # of 0.1, and samples are rounded at every joint


def test_the_first_bit_is_short_and_the_next_ones_grow(voice: KittenVoice, model: Model) -> None:
    voice._work = 0.0
    bits = list(voice.speak(LONG, "pt").sound)
    assert len(bits[0]) < 0.7 * VOICE_RATE
    assert max(len(bit) for bit in bits) > 2 * len(bits[0])
    assert max(model.frames) <= 130 + 2 * 8


def test_with_voice_ahead_there_is_time_for_longer_bits(voice: KittenVoice, model: Model) -> None:
    voice._work = 0.005
    in_a_hurry = next(iter(voice.speak(LONG, "pt").sound))
    voice._work = 0.005
    calmly = next(iter(voice.speak(LONG, "pt", ahead=3.0).sound))
    assert len(calmly) > 2 * len(in_a_hurry)


def test_a_bit_ends_where_the_voice_is_weakest(voice: KittenVoice, model: Model) -> None:
    voice._work = 0.0
    model.weak = (BREATH + 22,)
    bit = next(iter(voice.speak(LONG, "pt").sound))
    assert len(bit) == pytest.approx(22 * FRAME / 24000 * VOICE_RATE, abs=0.04 * VOICE_RATE)


def test_the_cost_of_a_frame_is_learned(voice: KittenVoice, model: Model, monkeypatch: pytest.MonkeyPatch) -> None:
    now = [0.0]
    run = model.run

    def slowly(wanted: list[str] | None, given: Mapping[str, Any]) -> list[Any]:
        now[0] += 0.0 if wanted else 0.03 * given[kitten._WORDS].shape[2]  # slower than the sound it makes
        return run(wanted, given)

    monkeypatch.setattr(kitten.time, "perf_counter", lambda: now[0])
    monkeypatch.setattr(model, "run", slowly)
    for _ in range(6):
        whole(voice.speak(LONG, "pt"))
    model.made.clear()
    assert len(list(voice.speak(LONG, "pt").sound)) == 1


def _hiss(strength: float) -> Audio:
    return np.asarray(strength * np.random.default_rng(7).normal(size=24000), np.float32)


def _vowel(pitch: float) -> Audio:
    time = np.arange(24000) / 24000
    return np.asarray(sum(np.sin(2 * np.pi * pitch * n * time) / n for n in range(1, 11)), np.float32)


@pytest.mark.parametrize("pitch", [110.0, 200.0, 300.0])
def test_the_hiss_over_a_vowel_is_taken_and_the_vowel_stays(pitch: float) -> None:
    dirty = _vowel(pitch) + _hiss(0.02)
    clean = kitten._cleaned(dirty, np.full(80, pitch, np.float32))
    before, after = (np.abs(np.fft.rfft(x * np.hanning(len(x)))) for x in (dirty, clean))
    harmonics = (pitch * np.arange(1, 11)).astype(int)
    assert after[harmonics] / before[harmonics] == pytest.approx(np.ones(10), abs=0.06)

    def taken(first: int, last: int) -> float:
        between = np.setdiff1d(np.arange(first, last), (harmonics[:, None] + np.arange(-3, 4)).ravel())
        return float(10 * np.log10(np.mean(after[between] ** 2) / np.mean(before[between] ** 2)))

    assert taken(400, 3500) < -1.5
    assert taken(6000, 11000) < -5.5


def test_a_consonant_keeps_its_hiss() -> None:
    hiss = _hiss(0.2)
    assert kitten._cleaned(hiss, np.ones(80, np.float32)) is hiss  # nobody is voicing it
    word = np.concatenate([_vowel(200.0)[:12000], hiss[:12000]])
    said = kitten._cleaned(word, np.repeat(np.array([200, 1], np.float32), 40))
    assert np.std(said[13000:]) == pytest.approx(np.std(word[13000:]), rel=0.02)
    buzz = 0.05 * _vowel(200.0) + hiss  # as in "z": it hisses with the voice under it
    said = kitten._cleaned(buzz, np.full(80, 200, np.float32))
    high = slice(6000, 11000)
    before, after = (np.std(np.abs(np.fft.rfft(x))[high]) for x in (buzz, said))
    assert 20 * np.log10(after / before) > -3.5


def test_the_soft_filter_takes_the_hard_part_and_leaves_the_rest() -> None:
    time = np.arange(VOICE_RATE) / VOICE_RATE

    def left(hertz: float) -> float:
        tone = np.sin(2 * np.pi * hertz * time).astype(np.float32)
        soft = kitten._mellowed(tone, 1.0)
        return float(20 * np.log10(np.std(soft[5000:-5000]) / np.std(tone[5000:-5000])))

    assert left(3100) == pytest.approx(-6, abs=0.6)
    assert left(260) == pytest.approx(2, abs=0.5)
    assert left(12000) == pytest.approx(0, abs=0.6)
