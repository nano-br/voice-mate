"""Packaging invariants of the companion: one dependency list, pinned builds, the
identities the installer shares with the running app, and how the installer build
finds Inno Setup."""

from __future__ import annotations

import ast
import re
import struct
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

from app import i18n
from app.companion import paths
from app.companion.contract import (
    APP_USER_MODEL_ID,
    AUTOSTART_RUN_VALUE,
    INSTALLER_APP_MUTEX,
    SINGLE_INSTANCE_MUTEX,
)
from app.companion.live.service import ENGINE_PROGRAM
from tools import build_installer

_ROOT = Path(__file__).resolve().parents[1]
_REQUIREMENTS = _ROOT / "requirements"
_ISS = _ROOT / "packaging" / "windows" / "voicemate-companion.iss"
_SPEC = _ROOT / "packaging" / "windows" / "voicemate-companion.spec"
# Installer languages: one per catalog of the app (Inno Setup's names).
_INSTALLER_LANGUAGES = {
    "english": "en",
    "brazilianportuguese": "pt_BR",
    "spanish": "es",
    "russian": "ru",
    "chinesesimplified": "zh_CN",
}
_DASHES = (chr(0x2014), chr(0x2013))  # em dash, en dash
_ASSETS = _ROOT / "app" / "companion" / "assets"
_ICON_SIZES = {16, 24, 32, 48, 64, 256}

# name [extras] specifier ; marker
_REQUIREMENT = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*([^;]*?)\s*(?:;\s*(.+))?$")


def test_the_bundle_has_what_the_light_engine_reads() -> None:
    """PyInstaller only finds the modules. Something else beside them has to be told to the spec."""
    spec = _SPEC.read_text(encoding="utf-8")
    assert '(ROOT / "app" / "light").rglob("*.npz")' in spec
    assert "datas=LIGHT_DATA," in spec
    light = (path for path in (_ROOT / "app" / "light").rglob("*") if path.is_file())
    assert {path.name for path in light if path.suffix not in (".py", ".pyc")} == {"lips.npz", "background.npz"}


def test_every_file_of_the_fox_is_in_the_bundle_where_the_app_looks_for_it() -> None:
    tree = ast.parse(_SPEC.read_text(encoding="utf-8"))
    (told,) = (node.value for node in tree.body if isinstance(node, ast.AugAssign) and "'fox'" in ast.dump(node.value))
    data = eval(compile(ast.Expression(told), str(_SPEC), "eval"), {"ROOT": _ROOT, "ASSETS_DIR": _ASSETS})  # noqa: S307
    packed = {f"{folder}/{Path(source).name}" for source, folder in data}
    fox = _ASSETS / "fox"
    assert packed == {path.relative_to(_ROOT).as_posix() for path in fox.rglob("*") if path.is_file()}
    assert len(packed) == len(data) and f"{fox.relative_to(_ROOT).as_posix()}/fur.npz" in packed


def test_the_characters_and_the_voices_are_out_of_the_open_license() -> None:
    """The MIT license lets anyone take what it covers, so it has to say itself what is not in it."""
    own = "app/companion/assets/LICENSE.md"
    assert (_ROOT / own).is_file() and (_ASSETS / "fox" / "CREDITS.md").is_file()
    assert "../LICENSE.md" in _text("app/companion/assets/fox/LICENSE.md")
    assert re.search(
        rf"^Copyright .* the voices .* not part of this Software .*{re.escape(own)}$", _text("LICENSE"), re.M
    )
    readmes = sorted(file.name for file in _ROOT.glob("README*.md"))
    assert len(readmes) == len(_INSTALLER_LANGUAGES) and all(own in _text(name) for name in readmes)
    assert '(str(ASSETS_DIR / "LICENSE.md"), "app/companion/assets")' in _SPEC.read_text(encoding="utf-8")


def test_every_file_of_the_fox_says_itself_whose_it_is() -> None:
    """One that was taken out of its folder has left the license behind: so each of them names it inside too."""
    np = pytest.importorskip("numpy")
    fox = [file for file in (_ASSETS / "fox").iterdir() if file.suffix != ".md"]
    assert {file.suffix for file in fox} == {".npz", ".webp"}
    for file in fox:
        if file.suffix == ".npz":
            with np.load(file) as data:
                notice = str(data["rights"])
        else:
            notice = file.read_bytes().decode("utf-8", "ignore")
        assert "LicenseRef-VoiceMate-Characters-Voices" in notice, file.name


def _text(name: str) -> str:
    return (_ROOT / name).read_text(encoding="utf-8")


def _left_out(name: str) -> list[str]:
    """One of the lists of modules that the spec keeps out of the bundle."""
    tree = ast.parse(_SPEC.read_text(encoding="utf-8"))
    (found,) = (
        node.value
        for node in tree.body
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id == name
    )
    return [node.value for node in ast.walk(found) if isinstance(node, ast.Constant) and isinstance(node.value, str)]


_WITHOUT = """
import importlib, sys

class Missing:
    def find_spec(self, name, path=None, target=None):
        if name in out:
            raise ModuleNotFoundError(f"{name} is not in the bundle", name=name)

out = set(sys.argv[1].split(","))
sys.meta_path.insert(0, Missing())
for name in sys.argv[2:]:
    importlib.import_module(name)
"""


def _opens_without(left_out: list[str], *modules: str) -> str:
    """What is said when the modules are imported and the ones that are left out are really missing."""
    command = [sys.executable, "-c", _WITHOUT, ",".join(left_out), *modules]
    ended = subprocess.run(command, cwd=_ROOT, capture_output=True, text=True, timeout=120, check=False)
    return ended.stderr if ended.returncode else ""


def test_the_windows_open_without_what_the_bundle_leaves_out() -> None:
    """A binding of Qt loads others by itself, where PyInstaller does not see it."""
    pytest.importorskip("PySide6.QtQuick")
    left_out = [*_left_out("ENGINE_EXCLUDES"), *(f"PySide6.{name}" for name in _left_out("QT_EXCLUDES"))]
    assert "torch" in left_out and "PySide6.QtSql" in left_out
    windows = (
        "app.companion.ui.app",
        "app.companion.ui.live.window",
        "app.companion.ui.live.setup",
        "app.companion.ui.live.fox.brush",
    )
    assert not _opens_without(left_out, *windows)
    assert "QtOpenGL" in _opens_without([*left_out, "PySide6.QtOpenGL"], *windows)


def test_the_light_engine_opens_without_what_the_bundle_leaves_out() -> None:
    pytest.importorskip("onnxruntime")
    left_out = _left_out("LIGHT_EXCLUDES")
    assert "PySide6" in left_out
    assert not _opens_without(left_out, "app.light.engine", "app.light.models", "onnxruntime")


def _canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _normalize_marker(marker: str | None) -> str:
    return re.sub(r"\s+", " ", (marker or "").replace("'", '"')).strip()


def _requirements(path: Path) -> dict[str, tuple[str, str]]:
    """{canonical name: (specifier, marker)} of a requirements file, `-r`/`-c` lines skipped."""
    entries: dict[str, tuple[str, str]] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split(" #", 1)[0].strip()
        if not line or line.startswith(("#", "-")):
            continue
        match = _REQUIREMENT.match(line)
        assert match, f"{path.name}: cannot parse {raw!r}"
        name, specifier, marker = match.groups()
        entries[_canonical(name)] = (specifier.replace(" ", ""), _normalize_marker(marker))
    return entries


def _poetry() -> dict[str, Any]:
    with (_ROOT / "pyproject.toml").open("rb") as file:
        pyproject = tomllib.load(file)
    poetry: dict[str, Any] = pyproject["tool"]["poetry"]
    return poetry


def test_ui_extra_lists_the_companion_requirements() -> None:
    poetry = _poetry()
    requirements = _requirements(_REQUIREMENTS / "companion.txt")

    declared = {_canonical(name): spec for name, spec in poetry["dependencies"].items()}
    assert requirements.pop("numpy") and isinstance(declared["numpy"], str)  # it comes with VoiceMate itself
    assert sorted(_canonical(name) for name in poetry["extras"]["ui"]) == sorted(requirements)
    for name, (specifier, marker) in requirements.items():
        spec = declared.get(name)
        assert isinstance(spec, dict), f"{name} must be an optional table in [tool.poetry.dependencies]"
        assert spec.get("optional") is True, f"{name} must be optional (only the `ui` extra installs it)"
        version = str(spec.get("version", "*"))
        assert (version if version != "*" else "") == specifier, f"{name}: {version!r} != {specifier!r}"
        assert _normalize_marker(spec.get("markers")) == marker, f"{name}: markers differ"


def test_tray_script_runs_the_companion() -> None:
    assert _poetry()["scripts"]["voice-mate-tray"] == "app.companion.main:main"


def test_constraints_pin_every_companion_package() -> None:
    pins = _requirements(_REQUIREMENTS / "companion-constraints.txt")
    for name, (specifier, _marker) in pins.items():
        assert re.fullmatch(r"==[\w.+!-]+", specifier), f"constraints must be exact pins: {name}{specifier}"
    wanted = _requirements(_REQUIREMENTS / "companion.txt") | _requirements(_REQUIREMENTS / "companion-dev.txt")
    assert sorted(set(wanted) - set(pins)) == []


def _iss_define(name: str) -> str:
    match = re.search(rf'^#define {name} "([^"]*)"$', _ISS.read_text(encoding="utf-8"), re.MULTILINE)
    assert match, f"#define {name} not found in {_ISS.name}"
    return match.group(1)


def test_installer_shares_the_app_identity() -> None:
    # Different values = a second taskbar button next to the pin, an installer that
    # does not notice the running app, or two "start at sign-in" entries.
    assert _iss_define("AppUserModelID") == APP_USER_MODEL_ID
    assert _iss_define("AppMutex") == INSTALLER_APP_MUTEX
    assert SINGLE_INSTANCE_MUTEX == "Local\\" + INSTALLER_APP_MUTEX
    assert _iss_define("RunValueName") == AUTOSTART_RUN_VALUE


def _iss_section(name: str) -> list[str]:
    """The non-comment lines of an .iss section."""
    lines: list[str] = []
    inside = False
    for raw in _ISS.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("["):
            inside = line == f"[{name}]"
            continue
        if inside and line and not line.startswith(";"):
            lines.append(line)
    return lines


def test_uninstaller_removes_the_not_copied_list() -> None:
    # pending.json holds transcription text (app/companion/pending_store.py): it, its temp
    # file and its .broken-* backups must not outlive the app in the user profile.
    assert paths.PENDING_FILE_NAME == "pending.json"
    entries = _iss_section("UninstallDelete")
    assert r'Type: files; Name: "{localappdata}\{#AppName}\pending.json*"' in entries
    # Before the folder itself, which only goes when it is empty.
    pending = next(i for i, line in enumerate(entries) if "pending.json" in line)
    folder = entries.index(r'Type: dirifempty; Name: "{localappdata}\{#AppName}"')
    assert pending < folder


def test_uninstaller_removes_the_models_and_the_voice_of_the_person() -> None:
    entries = _iss_section("UninstallDelete")
    for name in (paths.MODELS_DIR_NAME, paths.LIVE_DIR_NAME):
        assert rf'Type: filesandordirs; Name: "{{localappdata}}\{{#AppName}}\{name}"' in entries
    assert rf'Type: files; Name: "{{localappdata}}\{{#AppName}}\{paths.LIVE_PHRASES_NAME}*"' in entries


def test_the_bundle_has_the_light_engine_under_the_name_the_app_starts() -> None:
    match = re.search(r'^ENGINE_NAME = "(\w+)"', _SPEC.read_text(encoding="utf-8"), re.MULTILINE)
    assert match and f"{match.group(1)}.exe" == ENGINE_PROGRAM


def _installer_languages() -> dict[str, str]:
    """{language name: MessagesFile} of the [Languages] section."""
    languages: dict[str, str] = {}
    for line in _iss_section("Languages"):
        match = re.fullmatch(r'Name: "([^"]+)"; MessagesFile: "([^"]+)"', line)
        assert match, f"unexpected [Languages] line: {line!r}"
        languages[match.group(1)] = match.group(2)
    return languages


def test_installer_speaks_every_app_language() -> None:
    languages = _installer_languages()
    assert set(languages) == set(_INSTALLER_LANGUAGES)
    assert set(_INSTALLER_LANGUAGES.values()) == set(i18n._UI_LANGUAGE_CATALOGS.values())
    assert next(iter(languages)) == "english", "English first: the fallback language"
    for name, messages_file in languages.items():
        if not messages_file.startswith("compiler:"):
            # Vendored (Inno Setup ships no such translation): relative to the script.
            vendored = _ISS.parent / messages_file.replace("\\", "/")
            assert vendored.is_file(), f"{name}: {messages_file} not found"
            text = vendored.read_bytes().decode("utf-8")
            assert "[LangOptions]" in text and "[Messages]" in text, f"{name}: not an Inno Setup messages file"
    assert languages["chinesesimplified"] == r"languages\ChineseSimplified.isl"
    chinese = (_ISS.parent / "languages" / "ChineseSimplified.isl").read_text(encoding="utf-8")
    assert re.search(r"^LanguageID=\$0804$", chinese, re.MULTILINE), "not Simplified Chinese (LCID 0x0804)"
    assert (_ISS.parent / "languages" / "README.md").is_file(), "document where the vendored translation comes from"


@pytest.mark.parametrize("section", ["Messages", "CustomMessages"])
def test_installer_messages_exist_in_every_language(section: str) -> None:
    """A message defined for one language must be defined for all of them: a missing one
    falls back to Inno Setup's default text (English or the stock FinishedLabel)."""
    names: dict[str, set[str]] = {}
    for line in _iss_section(section):
        match = re.fullmatch(r"(\w+)\.(\w+)=(.+)", line)
        assert match, f"[{section}] entries must be language-qualified: {line!r}"
        language, name, text = match.groups()
        assert language in _INSTALLER_LANGUAGES, f"unknown language {language!r}"
        assert not any(dash in text for dash in _DASHES), f"em/en dash in {language}.{name}"
        names.setdefault(name, set()).add(language)
    assert names, f"[{section}] is empty"
    for name, languages in names.items():
        assert languages == set(_INSTALLER_LANGUAGES), (
            f"{name}: missing {sorted(set(_INSTALLER_LANGUAGES) - languages)}"
        )


def test_installer_script_is_utf8_without_bom() -> None:
    # ISCC reads a BOM-less script as UTF-8 since 6.3 (the #if VER check); a BOM or
    # another encoding would garble the Russian and Chinese messages.
    data = _ISS.read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf")
    data.decode("utf-8")
    assert b"\r\n" not in data


def test_frozen_build_keeps_the_qt_translation_of_every_language() -> None:
    """The spec drops Qt's translations except qtbase for each translated catalog
    (main.py installs it for Qt's own texts)."""
    match = re.search(r"translations/\(\?!qtbase_\(([^)]*)\)", _SPEC.read_text(encoding="utf-8"))
    assert match, "qtbase translation filter not found in the spec"
    kept = set(match.group(1).split("|"))
    assert kept == {catalog.lower() for catalog in i18n._UI_LANGUAGE_CATALOGS.values()} - {"en"}


def test_icon_has_every_size() -> None:
    data = (_ASSETS / "voicemate.ico").read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data)
    assert (reserved, kind) == (0, 1)
    sizes: set[int] = set()
    for index in range(count):
        width, height, _, _, _, bits, length, offset = struct.unpack_from("<BBBBHHII", data, 6 + 16 * index)
        side = width or 256
        assert (height or 256) == side and bits == 32
        image = data[offset : offset + length]
        if image.startswith(b"\x89PNG\r\n\x1a\n"):
            assert struct.unpack_from(">II", image, 16) == (side, side)
        else:
            assert struct.unpack_from("<Iii", image) == (40, side, 2 * side)  # BITMAPINFOHEADER
        sizes.add(side)
    assert sizes == _ICON_SIZES
    for size in _ICON_SIZES:
        assert (_ASSETS / f"voicemate-{size}.png").is_file()


def _fake_iscc(folder: Path) -> Path:
    folder.mkdir(parents=True)
    iscc = folder / "ISCC.exe"
    iscc.touch()
    return iscc


@pytest.fixture
def install_roots(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Empty per-user and machine-wide install roots, and no ISCC on PATH."""
    roots = {variable: tmp_path / variable for variable in ("LOCALAPPDATA", "ProgramFiles(x86)", "ProgramFiles")}
    for variable, root in roots.items():
        root.mkdir()
        monkeypatch.setenv(variable, str(root))
    monkeypatch.setattr(build_installer.shutil, "which", lambda _name: None)
    return roots


def test_find_iscc_takes_the_newest_inno_setup_across_roots(install_roots: dict[str, Path]) -> None:
    _fake_iscc(install_roots["LOCALAPPDATA"] / "Programs" / "Inno Setup 6")  # per user
    newest = _fake_iscc(install_roots["ProgramFiles(x86)"] / "Inno Setup 7")  # machine-wide
    _fake_iscc(install_roots["ProgramFiles"] / "Inno Setup 5")
    assert build_installer.find_iscc(None) == newest


def test_find_iscc_compares_versions_as_numbers(install_roots: dict[str, Path]) -> None:
    _fake_iscc(install_roots["ProgramFiles(x86)"] / "Inno Setup 9")
    newest = _fake_iscc(install_roots["LOCALAPPDATA"] / "Programs" / "Inno Setup 10")
    assert build_installer.find_iscc(None) == newest


def test_find_iscc_without_inno_setup_or_with_a_wrong_path(install_roots: dict[str, Path], tmp_path: Path) -> None:
    assert build_installer.find_iscc(None) is None
    assert build_installer.find_iscc(str(tmp_path / "missing" / "ISCC.exe")) is None
