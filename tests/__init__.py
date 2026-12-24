"""Shared test setup: a private data folder and no real audio devices.

Run everything with: python -m unittest
"""

import atexit
import os
import shutil
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import MagicMock

DATA = tempfile.mkdtemp(prefix="markus-test-")
atexit.register(shutil.rmtree, DATA, ignore_errors=True)
os.environ["MARKUS_DATA"] = DATA

for name in ("sounddevice", "faster_whisper", "faster_whisper.vad", "edge_tts", "pyttsx3", "pynput"):
    sys.modules[name] = MagicMock()
sys.modules["sounddevice"].PortAudioError = type("PortAudioError", (Exception,), {})
unread = type("NoAudioReceived", (Exception,), {})
sys.modules["edge_tts"].exceptions = SimpleNamespace(
    NoAudioReceived=unread, ConnectionClosedBeforeAudio=type("ConnectionClosedBeforeAudio", (unread,), {}))
