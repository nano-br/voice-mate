"""The compiled shaders in the repository are the ones of the sources next to them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QByteArray  # noqa: E402
from PySide6.QtGui import QShader  # noqa: E402

from tools import build_shaders  # noqa: E402

SOURCES = build_shaders.sources()
COMPILED = [source for source in SOURCES if source.suffix != ".glsl"]  # what others include is not one of them
RECORDED: dict[str, str] = json.loads(build_shaders.MANIFEST.read_text(encoding="utf-8"))


def test_the_manifest_lists_exactly_the_sources() -> None:
    assert SOURCES
    assert set(RECORDED) == {source.name for source in SOURCES}
    compiled = {source.name + ".qsb" for source in COMPILED}
    assert {path.name for path in build_shaders.FOLDER.glob("*.qsb")} == compiled


@pytest.mark.parametrize("source", SOURCES, ids=lambda source: source.name)
def test_a_changed_shader_was_compiled_again(source: Path) -> None:
    assert RECORDED.get(source.name) == build_shaders.digest(source), "run python tools/build_shaders.py"


@pytest.mark.parametrize("source", COMPILED, ids=lambda source: source.name)
def test_every_compiled_shader_is_one_qt_can_read(source: Path) -> None:
    compiled = source.with_name(source.name + ".qsb")
    shader = QShader.fromSerialized(QByteArray(compiled.read_bytes()))
    assert shader.isValid()
    kinds = {key.source() for key in shader.availableShaders()}
    # Windows would compile the source (HLSL) itself, with the window standing still for half a second.
    assert QShader.Source.DxbcShader in kinds and QShader.Source.HlslShader not in kinds


def test_line_endings_do_not_change_the_hash(tmp_path: Path) -> None:
    unix, windows = tmp_path / "unix.frag", tmp_path / "windows.frag"
    unix.write_bytes(b"void main() {\n}\n")
    windows.write_bytes(b"void main() {\r\n}\r\n")
    assert build_shaders.digest(unix) == build_shaders.digest(windows)


def test_the_shaders_of_the_mouth_and_of_the_light_behind_the_fox_are_among_them() -> None:
    new = {"cover.frag", "glow.frag", "jaws.frag", "jaws.vert", "mouth.frag", "mouth.vert", "window.frag"}
    assert new <= {source.name for source in COMPILED}
