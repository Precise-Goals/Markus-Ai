"""Checks every part Markus needs, and says how to fix what is missing."""

import psutil

import settings
from Core import llama_server
from Core.downloads import speech_model
from Core.llama_server import EngineError
from features import avatar
from sysutils.guardian import gpu_memory


GIB = 1024 ** 3
MEMORY = 3 * GIB  # the standard model needs about 2.5 GB, and Windows some more


def check_all():
    """(name, problem, needed) for each part. problem is "" when the part works."""
    yield "Settings", settings.problem(), False
    yield "AI engine", _problem(llama_server.engine_path), True
    yield "Chat model", _problem(lambda: llama_server.pick("chat")), True
    yield "Seeing the screen", _problem(lambda: llama_server.pick("vision")), False
    yield "Graphics card", "" if gpu_memory() else "No NVIDIA card found, so answers and hearing are slow.", False
    free = psutil.virtual_memory().available
    yield "Memory (RAM)", "" if free > MEMORY else (
        f"Only {free / GIB:.1f} GB is free, so the first answer can take a minute. Close programs you do not need."
    ), False
    yield "Speech recognition", "" if speech_model() else "Not downloaded yet. Run: markus-ai setup", False
    yield "Microphone", _sound("input"), False
    yield "Speakers", _sound("output"), False
    name = avatar.pick(settings.load())
    yield "Avatar", "" if avatar.installed(name) else "Not downloaded yet. Run: markus-ai setup", False
    yield "Answering", _problem(_answer), True


def _problem(check) -> str:
    try:
        check()
        return ""
    except EngineError as e:
        return str(e)


def _sound(kind: str) -> str:
    import sounddevice as sd

    try:
        sd.query_devices(kind=kind)
        return ""
    except (ValueError, sd.PortAudioError):
        return "Windows has none. Connect one, then choose it in Windows Settings, under Sound."


def _answer():
    from Core.brain_engine import MarkusBrain

    brain = MarkusBrain()
    try:
        "".join(brain.answer("Say hello."))
    finally:
        brain.close()
