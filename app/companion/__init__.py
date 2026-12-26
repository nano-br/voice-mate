"""VoiceMate companion: tray app that supervises the engine and owns the desktop side.

Must stay importable without the engine's dependencies (sounddevice, torch,
app.core): it ships alone on Windows. Only the fur of the fox takes numpy, and
only when there is a fox to show. tests/test_import_boundary.py enforces both.
See docs/companion-app.md.
"""
