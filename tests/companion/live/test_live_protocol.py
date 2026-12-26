"""The lines between the companion and the light engine."""

from __future__ import annotations

import pytest

from app.protocol.live import (
    Configure,
    ProtocolError,
    Say,
    SetActivity,
    ShortSaying,
    SpokenName,
    Take,
    WakePhrase,
    decode,
    encode,
)


@pytest.mark.parametrize(
    "message",
    [
        SetActivity("live"),
        Say(3, 1, "Deu certo!", mood="happy", last=True),
        Take("hey", "good", "AAAA", "oi, raposa", 0.91, 1.2, 0.38),
        Configure(
            models_dir="models",
            stt_pack="stt-quality",
            voice_pack="voice",
            language="pt",
            wake_phrases=(WakePhrase("hey", "Oi, raposa", ("AAAA", "BBBB"), ("oi raposa", ""), 0.38),),
            names=(SpokenName("Mate", "Meit"), SpokenName("Zoë")),
            ready=(ShortSaying("Claro!", "happy"), ShortSaying("Olha,")),
        ),
    ],
)
def test_a_message_arrives_as_it_left(message: SetActivity | Say | Take | Configure) -> None:
    line = encode(message)

    assert "\n" not in line
    assert decode(line) == message
    assert decode(line.encode()) == message


def test_a_message_of_another_version_is_ignored() -> None:
    assert decode('{"t": "SomethingNew", "value": 1}') is None


def test_a_field_of_another_version_is_ignored() -> None:
    line = encode(SetActivity("live"))

    assert decode(line[:-1] + ', "since": 3}') == SetActivity("live")


@pytest.mark.parametrize(
    "line",
    [
        "",
        "half a li",
        "[]",
        '{"activity": "live"}',
        encode(SetActivity("live")).replace("live", "asleep"),
        encode(SetActivity("live")).replace('"live"', "3"),
        b"\xff\xfe",
        pytest.param("[" * 100_000, id="without an end"),
    ],
)
def test_what_is_not_a_message_is_refused(line: str | bytes) -> None:
    with pytest.raises(ProtocolError):
        decode(line)
