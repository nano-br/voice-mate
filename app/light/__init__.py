"""The light engine: live conversation and dictation on the processor only.

It runs in its own process (`python -m app.light`, VoiceMateEngine.exe when packaged), a child of
the companion that talks to it with JSON lines (`app/protocol/live.py`). Design and measured
numbers: docs/research/live-conversation-design.md.
"""
