"""A model cut at some of its values, tried with one of a few operations that ONNX Runtime runs."""

from __future__ import annotations

import struct
from collections.abc import Mapping
from typing import Any

import numpy as np
import pytest

from app.light.runtime import session
from app.light.speaking.graph import Graph, _field, _value


def _node(kind: str, takes: list[str], gives: str) -> bytes:
    return _field(1, b"".join([*(_field(1, name) for name in takes), _field(2, gives), _field(4, kind)]))


def _weight(name: str, value: float) -> bytes:
    return _field(5, _field(1, 1) + _field(2, 1) + _field(8, name) + _field(9, struct.pack("<f", value)))


def _model() -> bytes:
    """`sound` = (`text` + 3) * 2 * `gain`, and `middle` is what is there after the sum."""
    graph = [
        _node("Add", ["text", "three"], "middle"),
        _node("Mul", ["middle", "two"], "louder"),
        _node("Mul", ["louder", "gain"], "sound"),
        _node("Neg", ["text"], "unused"),
        _field(2, "toy"),
        _weight("three", 3.0),
        _weight("two", 2.0),
        _value(11, "text", ("n",)),
        _value(11, "gain", (1,)),
        _value(12, "sound"),
        _value(12, "unused"),
    ]
    return _field(1, 8) + _field(7, b"".join(graph)) + _field(8, _field(2, 17))


TEXT = np.array([1.0, 2.0, 3.0], np.float32)
GAIN = np.array([0.5], np.float32)


def _run(model: bytes, given: Mapping[str, Any]) -> Any:  # noqa: ANN401
    return session(model).run(None, dict(given))


def test_two_parts_make_what_the_whole_makes() -> None:
    graph = Graph(_model())
    [middle] = _run(graph.part({"text": None}, ["middle"]), {"text": TEXT})
    assert middle == pytest.approx(TEXT + 3)
    [sound] = _run(graph.part({"middle": ("n",), "gain": None}, ["sound"]), {"middle": middle, "gain": GAIN})
    assert sound == pytest.approx(_run(_model(), {"text": TEXT, "gain": GAIN})[0])


def test_what_is_wanted_comes_in_the_order_it_was_asked() -> None:
    louder, middle = _run(Graph(_model()).part({"text": None}, ["louder", "middle"]), {"text": TEXT})
    assert louder == pytest.approx(2 * middle)


def test_a_part_only_carries_the_weights_it_uses() -> None:
    graph = Graph(_model())
    first, second = graph.part({"text": None}, ["middle"]), graph.part({"middle": ("n",), "gain": None}, ["sound"])
    assert (b"three" in first, b"two" in first) == (True, False)
    assert (b"three" in second, b"two" in second) == (False, True)


@pytest.mark.parametrize(("given", "wanted", "missing"), [("text", "melody", "melody"), ("middle", "sound", "gain")])
def test_another_model_is_not_cut_in_silence(given: str, wanted: str, missing: str) -> None:
    with pytest.raises(ValueError, match=f"nothing makes {missing}"):
        Graph(_model()).part({given: ("n",)}, [wanted])


def test_what_is_not_a_model_is_told() -> None:
    with pytest.raises((ValueError, IndexError)):
        Graph(b"\x0f\xff not a model")
