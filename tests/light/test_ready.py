"""A voice with some of what it says ready."""

from __future__ import annotations

import numpy as np

from app.light.speaking.ready import ReadyVoice
from light.bench import FakeModels


def test_what_was_rehearsed_is_said_at_once_in_any_mood() -> None:
    model = FakeModels()
    voice = ReadyVoice(model)
    voice.rehearse("Sure!", "en", "happy")
    voice.rehearse("Sure!", "en", "happy")
    made = model.halves

    first, again = voice.speak("Sure!", "en", "happy"), voice.speak("Sure!", "en", "calm", 0.5)
    assert np.array_equal(np.concatenate([*first.sound]), np.concatenate([*again.sound]))
    assert first.seconds > 0 and first.speech.encoded()
    assert (model.spoken, model.halves) == (["Sure!"], made)  # nothing else was made


def test_the_rest_is_made_when_it_is_asked_for() -> None:
    model = FakeModels()
    voice = ReadyVoice(model)
    voice.rehearse("Sure!", "en", "happy")
    voice.speak("Sure!", "es")
    voice.speak("Sure, at eleven.", "en", "calm")

    assert model.spoken == ["Sure!", "Sure!", "Sure, at eleven."]


def test_another_voice_has_to_rehearse_again() -> None:
    model = FakeModels()
    voice = ReadyVoice(model)
    voice.rehearse("Sure!", "en", "happy")
    voice.tune(3, 1.1, 1.0)
    voice.speak("Sure!", "en")

    assert model.tuned == [(3, 1.1, 1.0, ())]
    assert model.spoken == ["Sure!", "Sure!"]
