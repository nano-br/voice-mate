"""A part of a model: from some of its values to others.

The Portuguese voice is published as one model that goes from what is said to its sound. Halfway through, it has
decided how long, how high and how strong each sound is, and nobody else gets to see it. Cut in two at that point, its
melody can be changed before it is sound, and the sound can be made a bit at a time.

An ONNX file is a protocol buffer. The little that it takes to cut one is written here: the library for it would weigh
more than the rest of the engine.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

Shape = tuple[int | str, ...]  # a name where any size will do

# What is what in the messages of ONNX.
_GRAPH: Final = 7
_NODE, _NAME, _WEIGHTS, _INPUT, _OUTPUT = 1, 2, 5, 11, 12
_NODE_INPUT, _NODE_OUTPUT, _VALUE_NAME, _WEIGHTS_NAME = 1, 2, 1, 8
_FLOAT = 1


@dataclass(frozen=True)
class _Node:
    whole: memoryview
    takes: list[str]
    gives: list[str]


class Graph:
    """What is inside a model. It keeps the file in memory for as long as it lives."""

    def __init__(self, model: bytes) -> None:
        self._around: list[memoryview] = []  # which version of ONNX it is for, and the like
        self._nodes: list[_Node] = []
        self._weights: dict[str, memoryview] = {}
        self._ends: dict[int, dict[str, memoryview]] = {_INPUT: {}, _OUTPUT: {}}
        for number, whole, content in _fields(memoryview(model)):
            if number == _GRAPH:
                self._open(content)
            else:
                self._around.append(whole)

    def _open(self, graph: memoryview) -> None:
        for number, whole, content in _fields(graph):
            if number == _NODE:
                self._nodes.append(_Node(whole, _texts(content, _NODE_INPUT), _texts(content, _NODE_OUTPUT)))
            elif number == _WEIGHTS:
                self._weights[_texts(content, _WEIGHTS_NAME)[0]] = whole
            elif number in self._ends:
                self._ends[number][_texts(content, _VALUE_NAME)[0]] = whole

    def part(self, given: Mapping[str, Shape | None], wanted: Sequence[str]) -> bytes:
        """The model that makes `wanted`, in that order, out of `given`. The shape of what is given is the one that
        the model says when it is None. What is given or wanted halfway through is made of floats."""
        nodes = self._between(given, wanted)
        used = {name for node in nodes for name in node.takes}
        inputs, outputs = self._ends[_INPUT], self._ends[_OUTPUT]
        inside = [
            *(node.whole for node in nodes),
            _field(_NAME, "part"),
            *(whole for name, whole in self._weights.items() if name in used),
            *(inputs[name] if shape is None else _value(_INPUT, name, shape) for name, shape in given.items()),
            *(outputs[name] if name in outputs else _value(_OUTPUT, name) for name in wanted),
        ]
        return b"".join([*self._around, _head(_GRAPH, sum(len(piece) for piece in inside)), *inside])

    def _between(self, given: Mapping[str, Shape | None], wanted: Sequence[str]) -> list[_Node]:
        maker = {name: at for at, node in enumerate(self._nodes) for name in node.gives}
        needed: set[int] = set()
        missing = list(wanted)
        while missing:
            name = missing.pop()
            if name in given or name in self._weights or not name:  # without a name it is one that may be left out
                continue
            if name not in maker:
                raise ValueError(f"not the model this was written for: nothing makes {name}")
            if maker[name] not in needed:
                needed.add(maker[name])
                missing += self._nodes[maker[name]].takes
        return [self._nodes[at] for at in sorted(needed)]


# --- protocol buffers ---------------------------------------------------------------------------


def _fields(message: memoryview) -> Iterator[tuple[int, memoryview, memoryview]]:
    """Each field: its number, all of it, and only its content."""
    at = 0
    while at < len(message):
        start = at
        tag, at = _varint(message, at)
        kind = tag & 7
        if kind == 2:  # with its length
            size, content = _varint(message, at)
            at = content + size
        elif kind == 0:  # a number
            content = at
            _, at = _varint(message, at)
        elif kind in (1, 5):  # 64 and 32 bits
            content = at
            at += 8 if kind == 1 else 4
        else:
            raise ValueError("this is not a model")
        yield tag >> 3, message[start:at], message[content:at]


def _varint(message: memoryview, at: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        byte = message[at]
        at += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, at
        shift += 7


def _texts(message: memoryview, number: int) -> list[str]:
    return [str(content, "utf-8") for field, _, content in _fields(message) if field == number]


def _number(value: int) -> bytes:
    made = bytearray()
    while value > 0x7F:
        made.append(value & 0x7F | 0x80)
        value >>= 7
    made.append(value)
    return bytes(made)


def _head(number: int, size: int) -> bytes:
    return _number(number << 3 | 2) + _number(size)


def _field(number: int, value: int | str | bytes) -> bytes:
    if isinstance(value, int):
        return _number(number << 3) + _number(value)
    content = value.encode() if isinstance(value, str) else value
    return _head(number, len(content)) + content


def _value(number: int, name: str, shape: Shape | None = None) -> bytes:
    """What goes into a graph or comes out of it."""
    kind = _field(1, _FLOAT)
    if shape is not None:
        kind += _field(2, b"".join(_field(1, _field(1 if isinstance(size, int) else 2, size)) for size in shape))
    return _field(number, _field(_VALUE_NAME, name) + _field(2, _field(1, kind)))
