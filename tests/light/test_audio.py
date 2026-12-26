"""Rates, alignment and the clock of the audio path."""

from __future__ import annotations

import numpy as np
import pytest

from app.light.audio.aligner import ReferenceAligner
from app.light.audio.clip import ClipBuffer
from app.light.audio.devices import Block
from app.light.audio.resample import BlockResampler, block_rate, resample


def tone(rate: int, seconds: float, pitch: float = 440.0) -> np.ndarray:
    return np.sin(2 * np.pi * pitch * np.arange(int(rate * seconds)) / rate).astype(np.float32)


@pytest.mark.parametrize(
    "source, target", [(48000, 16000), (44100, 16000), (44100, 48000), (96000, 16000), (16000, 16000)]
)
def test_a_stream_changes_rate_without_changing_the_sound(source: int, target: int) -> None:
    resampler = BlockResampler(source, target)
    sound = tone(source, 0.5)
    size = resampler.source_block
    out = np.concatenate([resampler.push(sound[i : i + size]) for i in range(0, len(sound) - size + 1, size)])

    steady = out[len(out) // 4 : -len(out) // 4]
    assert len(out) == pytest.approx(target * 0.5, abs=resampler.target_block)
    assert np.abs(steady).max() == pytest.approx(1.0, abs=0.01)
    crossings = np.count_nonzero(np.diff(np.signbit(steady))) / 2 / (len(steady) / target)
    assert crossings == pytest.approx(440, abs=6)


def test_sounds_above_the_new_limit_disappear_instead_of_folding_back() -> None:
    assert np.abs(resample(tone(48000, 0.3, 11000.0), 48000, 16000)[400:-400]).max() < 0.01


def test_a_whole_recording_stays_aligned() -> None:
    click = np.zeros(44100, np.float32)
    click[22050:22060] = 1.0
    assert int(np.argmax(np.abs(resample(click, 44100, 16000)))) == pytest.approx(8001, abs=3)


def test_an_odd_rate_is_refused() -> None:
    with pytest.raises(ValueError, match="no common block"):
        block_rate(44099, 16000)


def test_the_microphone_waits_so_that_its_reference_is_never_late() -> None:
    aligner = ReferenceAligner(block=2, hold=2)
    heard = [aligner.push_microphone(np.full(2, i, np.float32)) for i in range(2)]
    assert heard == [None, None]
    aligner.push_reference(np.full(2, 7, np.float32))
    pair = aligner.push_microphone(np.full(2, 2, np.float32))
    assert pair is not None
    assert (pair[0][0], pair[1][0]) == (0, 7)
    silent = aligner.push_microphone(np.full(2, 3, np.float32))  # nothing is playing any more
    assert silent is not None
    assert silent[1].sum() == 0


class Room:
    """Every 10 ms a block of each side, with its number, unless one of them is late."""

    def __init__(self) -> None:
        self.aligner = ReferenceAligner(block=1)
        self.now = 0
        self.leads: list[int] = []  # how much later than the microphone's the reference is, in blocks

    def run(self, blocks: int, late: str = "") -> None:
        kept: dict[str, list[int]] = {"reference": [], "microphone": []}
        for _ in range(blocks):
            for side, held in kept.items():
                held.append(self.now)
                if side != late:
                    self._push(side, held)
            self.now += 1
        for side, held in kept.items():
            self._push(side, held)

    def _push(self, side: str, held: list[int]) -> None:
        while held:
            block = np.full(1, held.pop(0) + 1, np.float32)
            if side == "reference":
                self.aligner.push_reference(block)
            elif (pair := self.aligner.push_microphone(block)) is not None and pair[1][0]:
                self.leads.append(int(pair[1][0] - pair[0][0]))


@pytest.mark.parametrize("late", [2, 5, 9, 40])
def test_a_reference_that_was_late_is_soon_in_its_place_again(late: int) -> None:
    room = Room()
    for _ in range(4):
        room.run(300)
        room.run(late, "reference")
    room.run(200)

    assert min(room.leads[-100:]) >= 1  # never after its echo


def test_a_microphone_that_was_late_finds_its_own_reference() -> None:
    room = Room()
    room.run(300)
    lead = room.leads[-1]
    room.run(20, "microphone")
    room.run(5)

    assert set(room.leads[-25:]) == {lead}


def test_the_buffer_keeps_only_the_last_seconds_but_the_same_positions() -> None:
    buffer = ClipBuffer(seconds=1.0)
    for index in range(300):
        buffer.append(np.full(160, index, np.float32))

    assert buffer.end == 48000
    assert buffer.start == 32000
    assert buffer.read(47840, 48000).tolist() == [299.0] * 160
    assert len(buffer.read(0, 100)) == 0


def test_the_front_end_knows_when_each_sample_was_said() -> None:
    pytest.importorskip("pywebrtc_audio")
    from app.light.audio.frontend import FrontEnd

    front, ready = FrontEnd(), 0
    for index in range(200):
        late = 0.004 * (index % 3)  # the system hands blocks over a little late, never early
        block = Block("microphone", np.zeros(160, np.float32), 100.0 + 0.01 * (index + 1) + late)
        ready += sum(len(part) for part in front.push(block))

    assert ready == front.position == 160 * 197
    assert front.time_of(16000) == pytest.approx(101.0, abs=0.001)


def test_the_front_end_removes_what_the_computer_plays() -> None:
    pytest.importorskip("pywebrtc_audio")
    from app.light.audio.frontend import FrontEnd

    noise = np.random.default_rng(4).standard_normal(16000 * 6).astype(np.float32) * 0.1
    # 30 ms later, from the loudspeaker
    echo = np.asarray(0.5 * np.concatenate([np.zeros(480, np.float32), noise[:-480]]), np.float32)
    front, out = FrontEnd(), []
    for start in range(0, len(noise), 160):
        front.push(Block("loopback", noise[start : start + 160], 0.0))
        out += front.push(Block("microphone", echo[start : start + 160], start / 16000))
    left = np.concatenate(out)[-16000 * 2 :]

    assert np.sqrt((left**2).mean()) < 0.05 * np.sqrt((echo**2).mean())
