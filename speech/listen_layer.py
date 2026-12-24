"""
Module 1: The Listen Layer (STT - Strategies 1, 6, 11)
======================================================
Implements background microphone streaming, Silero VAD energy gating, and offline ASR
handling English, Hindi, and code-switched Hinglish.
Cleanly yields string transcripts to the Cognitive Router via non-blocking callbacks.
"""

import collections
import os
import queue
import sys
import threading
import time
from typing import Callable, Optional
import numpy as np
import sounddevice as sd

from config import (
    DEEP_LISTEN_PAUSE_SEC,
    MIC_RMS_THRESHOLD,
    PRE_ROLL_CHUNKS,
    TURN_PAUSE_SEC,
    VAD_SPEECH_CONT,
    VAD_SPEECH_START,
)
from speech.speech_to_text import ConversationalSTT
from sysutils import safe_print


class MarkusEar:
    """
    Audio Transcription Layer for Markus.
    Natively supports English, Hindi, and Hinglish.
    Operates within strict 450 MB RAM/VRAM budget.
    """

    def __init__(
        self,
        on_transcript: Optional[Callable[[str], None]] = None,
        on_listening_state: Optional[Callable[[bool], None]] = None,
        on_level: Callable[[float], None] = lambda level: None,
        on_problem: Callable[[str], None] = safe_print,
    ):
        self.on_transcript = on_transcript
        self.on_listening_state = on_listening_state

        # Instantiate core STT engine with Silero VAD and Whisper/Sherpa pipeline
        self._stt = ConversationalSTT(
            on_listening=self._handle_listening,
            on_heard=self._handle_heard,
            on_sleep=self._handle_sleep,
            on_level=on_level,
            on_problem=on_problem,
        )

    def _handle_listening(self):
        if self.on_listening_state:
            self.on_listening_state(True)

    def _handle_sleep(self):
        if self.on_listening_state:
            self.on_listening_state(False)

    def _handle_heard(self, transcript: str):
        if self.on_transcript:
            self.on_transcript(transcript)

    def start(self):
        """Starts background audio capture threads."""
        self._stt.start()

    def pause(self):
        """Mutes capture during synthesis to avoid acoustic echo."""
        self._stt.pause_listening()

    def resume(self):
        """Resumes active listening once response concludes."""
        self._stt.resume_listening()

    def set_deep_listening(self, enabled: bool):
        """Enables extended pause tolerance for long dictations."""
        self._stt.set_deep_listening(enabled)

    def stop(self):
        """Clean teardown of PortAudio streams."""
        self._stt.stop()
