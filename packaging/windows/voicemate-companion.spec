# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec of the VoiceMate companion (tray app) for Windows: onedir, windowed, with the
# light engine beside it.
#
# Build it with `make companion-build`, which runs from the repository root:
#   .venv-companion\Scripts\python -m PyInstaller --noconfirm --clean
#       --distpath dist --workpath build\companion packaging\windows\voicemate-companion.spec
# Output: dist\VoiceMate\VoiceMate.exe, dist\VoiceMate\VoiceMateEngine.exe and their
# dist\VoiceMate\_internal\, which voicemate-companion.iss packages into the installer.
#
# What goes into VoiceMate.exe: app.companion (except Linux-only modules), app.protocol, app.i18n
# with freshly compiled catalogs, the icons, the fox and its window, PySide6 (QtCore, QtGui,
# QtWidgets, QtNetwork, QtQuick), pywin32 and numpy, which only the fur of the fox needs. What stays
# out: the engine that runs in WSL and the Qt modules the app never uses.
#
# VoiceMateEngine.exe is app.light: the ears and the voice that run on the processor. It is another
# program so that nothing it does can stop the window, and its libraries (ONNX Runtime, sherpa-onnx)
# are only loaded by it. It speaks JSON lines with the companion, which starts it
# without a console. The models are downloaded by the app: they are not in the bundle.
#
# SPECPATH, workpath, Analysis, PYZ, EXE and COLLECT are globals that PyInstaller
# provides when it executes this file.

import importlib.util
import re
import subprocess
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import PySide6
from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po
from PyInstaller.utils.hooks import collect_data_files, collect_submodules
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

APP_NAME = "VoiceMate"
ENGINE_NAME = "VoiceMateEngine"  # app/companion/live/service.py starts it by this name
ROOT = Path(SPECPATH).resolve().parents[1]
LOCALES_DIR = ROOT / "app" / "i18n" / "locales"
ASSETS_DIR = ROOT / "app" / "companion" / "assets"
LIVE_DIR = ROOT / "app" / "companion" / "ui" / "live"
SKILL_ROOT = ROOT / "app" / "companion" / "assistant" / "skill"  # one voicemate-assistant folder per language

# The version rules are tools/release_check.py's (one SemVer definition for the release
# gate and the build): the spec is not importable, so this is where they are shared.
sys.path.insert(0, str(ROOT))
from tools.release_check import numeric_version, version_problems  # noqa: E402

# The stack of the engines. tests/test_import_boundary.py keeps the companion away from it;
# excluding it here turns an accidental import into an ImportError at startup instead
# of a silent gigabyte-sized bundle. (Of app.daemon the companion does use the hub, which needs
# the standard library only: the light engine is served by it.)
ENGINE_EXCLUDES = [
    "app.main",
    "app.core",
    "app.features",
    "app.cli",
    "app.setup",
    "numpy.f2py",
    "numpy.testing",
    "scipy",
    "sounddevice",
    "soundfile",
    "torch",
    "torchaudio",
    "faster_whisper",
    "ctranslate2",
    "whisper",
    "silero_vad",
    "onnxruntime",
    "claude_agent_sdk",
    "omnivoice",
    "kokoro",
    "voxcpm",
    "pyperclip",
    "keyboard",
    "mouse",
    "pynput",
    "evdev",
    "tkinter",
    "_tkinter",
]
# What the light engine never needs: the companion, and the tools that come with its libraries.
LIGHT_EXCLUDES = [
    "app.companion",
    "app.core",
    "app.features",
    "PySide6",
    "numpy.f2py",
    "numpy.testing",
    "onnxruntime.quantization",
    "onnxruntime.tools",
    "onnxruntime.transformers",
    "sympy",
    "tkinter",
    "_tkinter",
]
# The small networks that live beside its modules, which only bring the code by themselves.
LIGHT_DATA = [
    (str(path), path.parent.relative_to(ROOT).as_posix()) for path in sorted((ROOT / "app" / "light").rglob("*.npz"))
]
# Qt bindings PySide6-Essentials ships that the app does not use. QtOpenGL has to stay: QtQuick loads it by itself.
QT_EXCLUDES = [
    f"PySide6.{name}"
    for name in (
        "QtConcurrent",
        "QtDBus",
        "QtDesigner",
        "QtHelp",
        "QtOpenGLWidgets",
        "QtPrintSupport",
        "QtQuickControls2",
        "QtQuickTest",
        "QtQuickWidgets",
        "QtSql",
        "QtSvg",
        "QtSvgWidgets",
        "QtTest",
        "QtUiTools",
        "QtXml",
    )
]
# Files the Qt hooks collect anyway (plugins of QtGui/QtNetwork, every QML module and their
# dependencies) that the companion does not need. Matched against the destination path, lower case,
# with forward slashes. The UI takes its own strings from gettext (`app.i18n._`); of
# Qt's translations only qtbase pt_BR, es, ru and zh_CN stay, so main.py can install a QTranslator
# for Qt's standard texts (the Undo/Cut/Copy/Paste context menu of text fields).
QT_UNUSED_FILES = re.compile(
    r"^pyside6/("
    r"translations/(?!qtbase_(pt_br|es|ru|zh_cn)\.qm$)"
    r"|opengl32sw\.dll$"  # software OpenGL: the widgets use the raster engine, the live window Direct3D
    r"|d3dcompiler_47\.dll$"  # Windows 10+ ships its own copy
    r"|qt6(?!(core|gui|widgets|network|opengl|qml|qmlmeta|qmlmodels|qmlworkerscript|quick|quicktemplates2)\.dll$)"
    r"|plugins/(generic|networkinformation|platforminputcontexts|qmllint|qmltooling|scenegraph|tls|iconengines)/"
    r"|plugins/platforms/(?!qwindows\.dll$)"
    r"|plugins/imageformats/(?!(qico|qwebp)\.dll$)"  # PNG is built into QtGui; the fox is .webp
    r"|qml/(?!qtqml/(qmldir|qmlplugin\.dll|models/|workerscript/)|qtquick/(qmldir|qtquick2plugin\.dll|templates/))"
    r"|qml/.*\.qmltypes$"  # for editors
    r")"
    # OpenSSL for the dropped Qt TLS plugin. PySide6 does not ship it, so PyInstaller
    # resolves it from PATH (Git for Windows has a copy): never bundle that. Python's
    # own libssl-3.dll / libcrypto-3.dll (for urllib and hashlib) stay.
    r"|^lib(ssl|crypto)-3-x64\.dll$"
)

ENGINE_UNUSED_FILES = re.compile(
    r"^(onnxruntime/capi/onnxruntime\.dll"
    r"|sherpa_onnx/lib/sherpa-onnx-c(xx)?-api\.(dll|lib)"
    r"|sherpa_onnx/include/.*"
    r")$"
)


def project_version() -> str:
    """SemVer 2.0 (docs/releasing.md): a PEP 440 spelling such as 0.2.0rc1 is refused, its
    digits would turn into the numeric version 0.2.0.1, which sorts after the final 0.2.0."""
    with (ROOT / "pyproject.toml").open("rb") as file:
        version = str(tomllib.load(file)["tool"]["poetry"]["version"])
    problems = version_problems(version)
    if problems:
        raise SystemExit(f"{problems[0]}: see docs/releasing.md")
    return version


def baked_version_file(version: str, out_dir: Path) -> list[tuple[str, str]]:
    """app/companion/VERSION in the bundle: the frozen app has no pyproject.toml and no
    distribution metadata, so app/companion/version.py reads the version from there."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "VERSION"
    path.write_bytes(version.encode("utf-8") + b"\n")
    return [(str(path), "app/companion")]


def version_resource(version: str, name: str, description: str) -> VSVersionInfo:
    """Explorer's Details tab, Task Manager's process name and the installer's version.

    The numeric version is MAJOR.MINOR.PATCH.0 for every build of that version, the
    pre-releases included (0.2.0-rc.1 is 0.2.0.0, like 0.2.0): only the strings carry
    the suffix. The installer copies its files with `ignoreversion`, so an equal
    numeric version never keeps an older file.
    """
    numbers = numeric_version(version)
    strings = [
        StringStruct("CompanyName", "NanoBR"),
        StringStruct("FileDescription", description),
        StringStruct("FileVersion", version),
        StringStruct("InternalName", name),
        StringStruct(
            "LegalCopyright",
            "Copyright (c) 2026 Álli Terhorst. Code: MIT License. The characters and the voices: all rights reserved.",
        ),
        StringStruct("OriginalFilename", f"{name}.exe"),
        StringStruct("ProductName", APP_NAME),
        StringStruct("ProductVersion", version),
    ]
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo([StringTable("040904B0", strings)]),
            VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
        ],
    )


def compile_catalogs(out_dir: Path) -> list[tuple[str, str]]:
    """Compile every voicemate.po (like `pybabel compile`) into the build directory.

    The .mo files in the source tree are gitignored build products and may be stale,
    so the bundle always gets fresh ones. A fuzzy or broken catalog fails the build
    instead of shipping an app that silently falls back to English.
    """
    datas = []
    for po_path in sorted(LOCALES_DIR.glob("*/LC_MESSAGES/voicemate.po")):
        language = po_path.parents[1].name
        with po_path.open("rb") as file:
            catalog = read_po(file, locale=language)
        if catalog.fuzzy:
            raise SystemExit(f"{po_path} is marked fuzzy: review it before building")
        problems = [f"{message.id!r}: {error}" for message, errors in catalog.check() for error in errors]
        if problems:
            raise SystemExit(f"{po_path} has errors:\n" + "\n".join(problems))
        mo_path = out_dir / language / "LC_MESSAGES" / "voicemate.mo"
        mo_path.parent.mkdir(parents=True, exist_ok=True)
        with mo_path.open("wb") as file:
            write_mo(file, catalog, use_fuzzy=False)
        # app.i18n looks for <package dir>/locales/<language>/LC_MESSAGES/voicemate.mo.
        datas.append((str(mo_path), f"app/i18n/locales/{language}/LC_MESSAGES"))
    if not datas:
        raise SystemExit(f"no catalogs found under {LOCALES_DIR}")
    return datas


def compile_qml(out_dir: Path) -> list[tuple[str, str]]:
    """What Qt makes of each QML file, to lie beside it (.qmlc).

    Without it, the first opening after an installation stops to compile them all. Qt ignores one that
    was made for another version of it, and compiles the file as usual.
    """
    compiler = Path(PySide6.__file__).parent / "qmlcachegen.exe"
    out_dir.mkdir(parents=True, exist_ok=True)

    def compiled(path: Path) -> tuple[str, str]:
        out = out_dir / f"{path.name}c"
        subprocess.run([compiler, "--only-bytecode", "-o", out, path], check=True)
        return str(out), "app/companion/ui/live/qml"

    with ThreadPoolExecutor(4) as pool:
        return list(pool.map(compiled, sorted((LIVE_DIR / "qml").glob("*.qml"))))


def is_unused_qt_file(entry: tuple[str, str, str]) -> bool:
    return QT_UNUSED_FILES.match(entry[0].replace("\\", "/").lower()) is not None


def is_unused_engine_file(entry: tuple[str, str, str]) -> bool:
    """The Python binding has ONNX Runtime inside: its .dll is for programs in C. The same goes for
    the C and C++ interfaces of sherpa-onnx."""
    return ENGINE_UNUSED_FILES.match(entry[0].replace("\\", "/").lower()) is not None


def program(analysis: Analysis, name: str, description: str, console: bool) -> EXE:
    return EXE(
        PYZ(analysis.pure),
        analysis.scripts,
        [],
        exclude_binaries=True,
        name=name,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,  # UPX-packed Qt DLLs break and trip antivirus heuristics
        console=console,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=[str(ICON)],
        version=version_resource(VERSION, name, description),
    )


VERSION = project_version()
ICON = ASSETS_DIR / "voicemate.ico"

# The programs, their folders and the files beside the code.
hiddenimports = collect_submodules(
    "app.companion", filter=lambda name: "linux" not in name.split(".")
) + collect_submodules("app.protocol")
datas = compile_catalogs(Path(workpath) / "locales")
# The Claude Desktop port (app/companion/win/claude_desktop.py) loads uiautomation lazily, so the
# analysis does not see it: collect it with comtypes (its COM bindings and the native helper DLLs).
# Skipped when the build environment lacks them: the port then reports itself unavailable at run time.
if importlib.util.find_spec("uiautomation") is not None:
    hiddenimports += collect_submodules("uiautomation") + collect_submodules("comtypes")
    datas += collect_data_files("uiautomation") + collect_data_files("comtypes")
datas += [(str(path), "app/companion/assets") for path in sorted(ASSETS_DIR.glob("voicemate*.*"))]
datas += [(str(ASSETS_DIR / "LICENSE.md"), "app/companion/assets")]  # the license of the characters and the voices
datas += [  # its fur and its eyes, its own notice, and the credit to whom its head follows
    (str(path), path.parent.relative_to(ROOT).as_posix())
    for path in sorted((ASSETS_DIR / "fox").rglob("*"))
    if path.is_file()
]
# The live window: its QML and the compiled shaders (their sources stay in the repository).
datas += [(str(path), "app/companion/ui/live/qml") for path in sorted((LIVE_DIR / "qml").iterdir())]
datas += compile_qml(Path(workpath) / "qml")
datas += [(str(path), "app/companion/ui/live/shaders") for path in sorted((LIVE_DIR / "shaders").glob("*.qsb"))]
# The assistant skill app/companion/assistant/skill_install.py copies into ~/.claude/skills.
datas += [
    (str(path), path.parent.relative_to(ROOT).as_posix())
    for path in sorted(SKILL_ROOT.glob("*/voicemate-assistant/*"))
    if path.is_file()
]
# The packaged Claude Desktop profile app/companion/win/desktop_profile.py reads (selectors and timings as data).
datas += [(str(ROOT / "app" / "companion" / "win" / "profiles" / "claude-desktop.json"), "app/companion/win/profiles")]
datas += [  # the manual, for the live conversation to answer questions about VoiceMate
    (str(path), "app/companion/manual")
    for stem in ("configuration", "troubleshooting", "install-guide", "assistant")
    for path in sorted((ROOT / "docs").glob(f"{stem}*.md"))
]
datas += baked_version_file(VERSION, Path(workpath) / "version")

a = Analysis(
    [str(Path(SPECPATH) / "voicemate_launcher.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=ENGINE_EXCLUDES + QT_EXCLUDES,
    noarchive=False,
    optimize=0,
)
a.binaries = [entry for entry in a.binaries if not is_unused_qt_file(entry)]
a.datas = [entry for entry in a.datas if not is_unused_qt_file(entry)]

engine = Analysis(
    [str(Path(SPECPATH) / "voicemate_engine_launcher.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=LIGHT_DATA,
    hiddenimports=collect_submodules("app.light"),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=LIGHT_EXCLUDES,
    noarchive=False,
    optimize=0,
)
engine.binaries = [entry for entry in engine.binaries if not is_unused_engine_file(entry)]
engine.datas = [entry for entry in engine.datas if not is_unused_engine_file(entry)]

coll = COLLECT(
    program(a, APP_NAME, APP_NAME, console=False),
    a.binaries,
    a.datas,
    program(engine, ENGINE_NAME, f"{APP_NAME} (voice)", console=True),
    engine.binaries,
    engine.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=APP_NAME,
)
