"""
System Lifecycle & Memory Management Utilities for Markus
=========================================================
Handles RAM garbage collection, GPU VRAM release, audio stream closure,
and clean termination of subprocesses (llama-server.exe).
"""

import gc
import os
import sys
from typing import Any, Optional


def flush_system_memory(
    brain: Optional[Any] = None,
    stt: Optional[Any] = None,
    tts: Optional[Any] = None,
    hard_exit: bool = False,
):
    """
    Performs complete memory and resource cleanup:
      1. Stops and closes microphone input streams (STT).
      2. Stops audio output playback and PortAudio streams (TTS).
      3. Terminates background llama-server.exe (releasing ~1.1 GB VRAM).
      4. Executes Python garbage collection to free unreferenced buffers.
      5. Optionally exits the process cleanly.
    """
    # 1. Stop STT audio capture
    if stt is not None:
        try:
            stt.stop()
        except Exception:
            pass

    # 2. Stop TTS playback
    if tts is not None:
        try:
            tts.stop()
        except Exception:
            pass

    # 3. Stop PortAudio global streams
    try:
        import sounddevice as sd
        sd.stop()
    except Exception:
        pass

    # 4. Stop Brain LLM server (freeing GPU VRAM)
    if brain is not None:
        try:
            brain.close()
        except Exception:
            pass

    # 5. Flush Python heap and run garbage collection
    gc.collect()

    if hard_exit:
        print("[Memory flushed and all resources freed. Markus shutting down cleanly.]")
        os._exit(0)
