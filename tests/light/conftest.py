"""The light engine's tests need its libraries (requirements/light.txt); without them they are skipped."""

from importlib.util import find_spec

_NEEDED = ("numpy", "onnxruntime", "pywebrtc_audio")

collect_ignore_glob = [] if all(find_spec(name) for name in _NEEDED) else ["test_*.py"]
