"""Compile the shaders of the live conversation (app/companion/ui/live/shaders).

The compiled files are in the repository, so nobody needs this to run or to package VoiceMate:
Qt's shader compiler comes only with the large PySide6-Addons package, and Microsoft's with the Windows
SDK: with it a graphics card of Windows gets what it can run. Without it Windows would compile the source
when the fox first appears, and the window would stand still for half a second. After changing a shader,
on Windows:

    pip install PySide6-Addons     (any environment, the same version as PySide6-Essentials)
    python tools/build_shaders.py  [path of qsb, when it is not in this environment]

`shaders.json` keeps the hash of every source, and a test fails when one changed and was not compiled.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "app" / "companion" / "ui" / "live" / "shaders"
MANIFEST = FOLDER / "shaders.json"
# Direct3D 11 (compiled: -c), OpenGL (ES) 3 and Metal, next to the SPIR-V that is always there.
TARGETS = ("-c", "--hlsl", "50", "--glsl", "300 es,330", "--msl", "20")


def digest(source: Path) -> str:
    """The same on every system: a checkout may have other line endings."""
    return hashlib.sha256(source.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def sources() -> list[Path]:
    """What is compiled, and what the others include (`*.glsl`)."""
    return sorted([*FOLDER.glob("*.vert"), *FOLDER.glob("*.frag"), *FOLDER.glob("*.glsl")])


def compiler() -> Path:
    if len(sys.argv) > 1:
        return Path(sys.argv[1])
    import PySide6

    name = "qsb.exe" if sys.platform == "win32" else "qsb"
    return Path(PySide6.__file__).with_name(name)


def microsofts() -> Path | None:
    """The folder of fxc.exe, that qsb looks for in PATH."""
    if found := shutil.which("fxc"):
        return Path(found).parent
    kits = Path(os.environ.get("ProgramFiles(x86)", "")) / "Windows Kits" / "10" / "bin"
    newest = max(kits.glob("*/x64/fxc.exe"), default=None)
    return newest.parent if newest is not None else None


def main() -> int:
    qsb, sdk = compiler(), microsofts()
    if not qsb.is_file():
        print(f"{qsb} is not there: install PySide6-Addons, or give the path of qsb")
        return 1
    if sdk is None:
        print("fxc.exe is not there: install the Windows SDK")
        return 1
    seen = {**os.environ, "PATH": os.pathsep.join((os.environ["PATH"], str(sdk)))}
    done = {}
    for source in sources():
        done[source.name] = digest(source)
        if source.suffix == ".glsl":
            continue
        target = source.with_name(source.name + ".qsb")
        command = [str(qsb), *TARGETS, "-o", str(target), str(source)]
        if subprocess.run(command, check=False, env=seen).returncode:
            print(f"{source.name} does not compile")
            return 1
        print(f"{target.name}: {target.stat().st_size} bytes")
    MANIFEST.write_text(json.dumps(done, indent=2) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
