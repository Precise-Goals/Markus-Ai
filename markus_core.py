"""
================================================================================
           PROJECT MARKUS: EDGE AI ASSISTANT (JARVIS ARCHITECTURE)
================================================================================
Copyright (c) 2026 Sarthak. All Rights Reserved.
Licensed under the Sarthak Proprietary & Source-Available License.

Hardware Target : NVIDIA GeForce GTX 1650 Ti (Strict 4GB VRAM ceiling)
VRAM Budget     : Brain <= 1.3 GB | Voice <= 1.2 GB | Ear <= 450 MB | Headroom >= 1.0 GB
Operating Paradigm: 100% Offline, Zero-Cloud, Asynchronous Producer-Consumer Pipeline
Modules:
  - Module 1: MarkusEar      (Audio Capture, Silero VAD, Multilingual STT)
  - Module 2: Tools          (The model picks one, Core/tools.py runs it)
  - Module 3: MarkusMemory   (Dual-Bank ChromaDB Vector Vault & Auto-Logger)
  - Module 4: MarkusBrain    (Qwen-2.5-1.5B GGUF Real-Time Clean Token Streamer)
  - Module 5: MarkusVoice    (Sentence-Streaming Expressive Audio Synthesizer)
  - Module 6: MarkusGuardian (VRAM/RAM Guard, OOM Safety, Local Path Enforcer)
================================================================================
"""

import threading
import time
from typing import Optional

import settings
from Core.brain_engine import MarkusBrain
from Core.memory_vault import MarkusMemory
from Core.tools import Result, ToolError, run
from features.greetings import greeting
from speech.listen_layer import MarkusEar
from speech.voice_layer import MarkusVoice
from sysutils.guardian import gpu_memory
from sysutils.pipeline_tracker import tracker
from sysutils.terminal import print_banner, safe_print


class MarkusCore:
    """
    Central Asynchronous Engine Orchestration Controller.
    Coordinates all decoupled subsystems via non-blocking producer-consumer queues.
    """

    def __init__(self, on_event=lambda kind, value: None):
        """on_event hears about each "state" (LISTENING, THINKING, SPEAKING or STANDBY), what was "heard"
        and each "answer"."""
        self.on_event = on_event
        print_banner()

        gpu = gpu_memory()
        if gpu:
            safe_print(f"[Core ⚙️] {gpu.name}: {gpu.used_mb} of {gpu.total_mb} MB in use")

        # 2. Initialize Memory Vault (Dual-Bank ChromaDB)
        safe_print("[Core ⚙️] Initializing Dual-Bank ChromaDB Memory Vault...")
        self.memory = MarkusMemory()

        self.brain = MarkusBrain()

        # 5. Initialize Voice Layer (Sentence-Streaming TTS)
        safe_print("[Core ⚙️] Initializing Sentence-Streaming Voice Synthesizer...")
        self.voice = MarkusVoice()

        # 6. Initialize Listen Layer (Microphone Stream & VAD)
        safe_print("[Core ⚙️] Initializing Multilingual Listen Layer (Ear)...")
        self.ear = MarkusEar(
            on_transcript=self._on_speech_heard,
            on_listening_state=self._on_listening_state_change,
        )

        self._processing_lock = threading.Lock()
        safe_print("\nReady.\n")

        # Initial Startup Greeting
        self._boot_greeting()

    def _boot_greeting(self):
        """Say hello as soon as everything is ready."""
        s = settings.load()
        words = greeting(s, time.localtime().tm_hour)
        safe_print(f"{s['ai_name']}: {words}")
        self.on_event("state", "SPEAKING")
        self.on_event("answer", words)
        try:
            self.voice.speak(words)
        except Exception:
            pass

    def _on_listening_state_change(self, is_listening: bool):
        """Callback for STT listening state updates."""
        self.on_event("state", "LISTENING" if is_listening else "STANDBY")
        if is_listening:
            safe_print("[READY 🟢] Listening...", end="\n")
        else:
            safe_print("[SLEEP 💤] Standby mode.", end="\n")

    def _on_speech_heard(self, transcript: str):
        """
        Non-blocking dispatch routing user speech:
          1. The model picks a tool, which may already give the answer
          2. Memory RAG Context Injection
          3. Brain Stream -> Voice Synthesis
          4. Asynchronous Transaction Logging
        """
        clean_transcript = transcript.strip()
        if not clean_transcript:
            return

        # 1. Pause microphone capture during execution
        self.ear.pause()
        self.on_event("heard", clean_transcript)
        self.on_event("state", "THINKING")

        try:
            # 2. Let the model pick a tool, and run it
            try:
                result = run(*self.brain.choose_tool(clean_transcript))
            except ToolError as problem:
                result = Result(say=str(problem))
            if result.say:
                safe_print(f"Markus: {result.say}")
                self.on_event("state", "SPEAKING")
                self.on_event("answer", result.say)
                self.voice.speak(result.say)
                self.memory.record_interaction_async(clean_transcript, result.say)
                return

            # 3. Conversational Query -> Retrieve Dual-Bank Context
            tracker.step_brain_thinking()
            context = result.context
            if not context and not result.picture:
                context = self.memory.retrieve_context(clean_transcript, top_k=2)

            safe_print("Markus: ", end="", flush=True)

            response_tokens = []

            def token_stream_tee():
                """Feeds tokens to stdout and TTS generator simultaneously."""
                self.on_event("state", "SPEAKING")
                for token in self.brain.answer(clean_transcript, context, picture=result.picture):
                    safe_print(token, end="")
                    response_tokens.append(token)
                    yield token

            # 4. Zero-Latency Voice Streaming
            self.voice.stream_and_play(token_stream_tee())
            safe_print("")

            full_response = "".join(response_tokens).strip()

            # 5. Background Asynchronous Memory Transaction Logging
            if full_response:
                self.on_event("answer", full_response)
                self.memory.record_interaction_async(clean_transcript, full_response)

        except Exception as e:
            safe_print(f"\n[Core Error]: {e}")
        finally:
            time.sleep(0.12)
            # 6. Resume Ear only after complete playback finishes
            self.ear.resume()

    def start(self):
        """Starts main agent event loop."""
        try:
            self.ear.start()
        except (KeyboardInterrupt, SystemExit):
            pass
        finally:
            self.shutdown()

    def shutdown(self):
        """Clean shutdown freeing VRAM and PortAudio devices."""
        safe_print("\n[Shutting down Markus subsystems cleanly...]")
        if hasattr(self, "ear") and self.ear:
            try:
                self.ear.stop()
            except Exception:
                pass
        if hasattr(self, "voice") and self.voice:
            try:
                self.voice.stop()
            except Exception:
                pass
        if hasattr(self, "brain") and self.brain:
            try:
                self.brain.close()
            except Exception:
                pass
        safe_print("[Markus offline. VRAM and memory flushed.]")


if __name__ == "__main__":
    from config import adopt_old_data

    adopt_old_data()
    app = MarkusCore()
    app.start()
