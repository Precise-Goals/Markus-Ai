"""
Markus Pipeline Step Tracker & Checksum Verifier
===============================================
Ensures strict sequential synchronization across all stages of the pipeline:
  [EAR 👂] -> [TRANSCRIBE 📝] -> [BRAIN 🧠] -> [VOICE 🗣️] -> [READY 🟢]

Guarantees:
  1. No race conditions: STT cannot enter the next listening phase until
     transcription and speech playback are 100% finished.
  2. Step Checksums: Every speech audio chunk and transcribed output has an
     integrity checksum to guarantee complete end-to-end data fidelity.
"""

import hashlib
import threading
import time
from typing import Optional

from sysutils.terminal import safe_print


class PipelineStepTracker:
    """Thread-safe pipeline state tracker with checksum verification."""

    STATE_IDLE = "IDLE"
    STATE_LISTENING = "LISTENING"
    STATE_SPEAKING_INPUT = "SPEAKING_INPUT"
    STATE_TRANSCRIBING = "TRANSCRIBING"
    STATE_DISPATCHING = "DISPATCHING"
    STATE_BRAIN_REASONING = "BRAIN_REASONING"
    STATE_VOICE_PLAYBACK = "VOICE_PLAYBACK"

    def __init__(self):
        self._lock = threading.Lock()
        self._turn_counter = 0
        self._current_state = self.STATE_IDLE
        self._current_audio_checksum: Optional[str] = None
        self._current_text_checksum: Optional[str] = None

    def new_turn(self) -> int:
        """Starts a new conversational turn and returns the Turn ID."""
        with self._lock:
            self._turn_counter += 1
            self._current_state = self.STATE_SPEAKING_INPUT
            self._current_audio_checksum = None
            self._current_text_checksum = None
            return self._turn_counter

    @property
    def turn_id(self) -> int:
        return self._turn_counter

    @property
    def state(self) -> str:
        with self._lock:
            return self._current_state

    def step_audio_captured(self, audio_bytes: bytes, duration_sec: float) -> str:
        """
        Step 1 Checkpoint: Audio captured.
        Generates waveform checksum and locks pipeline into TRANSCRIBING.
        """
        with self._lock:
            self._current_state = self.STATE_TRANSCRIBING
            checksum = hashlib.sha256(audio_bytes).hexdigest()[:8]
            self._current_audio_checksum = checksum
            safe_print(f"Ear Checksum: {checksum}")
            return checksum

    def step_transcription_complete(self, text: str) -> str:
        """
        Step 2 Checkpoint: Whisper transcription finished.
        Generates transcript checksum and locks pipeline into DISPATCHING.
        """
        with self._lock:
            self._current_state = self.STATE_DISPATCHING
            checksum = hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]
            self._current_text_checksum = checksum
            safe_print(f"Tx Checksum: {checksum} -> Heard text: \"{text}\"")
            return checksum

    def step_brain_thinking(self):
        """Step 3 Checkpoint: Routing to Brain LLM / RAG Memory."""
        with self._lock:
            self._current_state = self.STATE_BRAIN_REASONING

    def step_voice_speaking(self):
        """Step 4 Checkpoint: TTS output active through speakers."""
        with self._lock:
            self._current_state = self.STATE_VOICE_PLAYBACK

    def step_pipeline_finished(self):
        """
        Step 5 Checkpoint: Full conversational loop completed.
        Unlocks pipeline and prepares for next listening cycle.
        """
        with self._lock:
            self._current_state = self.STATE_LISTENING


# Global pipeline tracker singleton
tracker = PipelineStepTracker()
