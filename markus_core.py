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
  - Module 2: MarkusRouter   (Fast Intent Interceptor & Local Native Commands)
  - Module 3: MarkusMemory   (Dual-Bank ChromaDB Vector Vault & Auto-Logger)
  - Module 4: MarkusBrain    (Qwen-2.5-1.5B GGUF Real-Time Clean Token Streamer)
  - Module 5: MarkusVoice    (Sentence-Streaming Expressive Audio Synthesizer)
  - Module 6: MarkusGuardian (VRAM/RAM Guard, OOM Safety, Local Path Enforcer)
================================================================================
"""

import asyncio
import sys
import threading
import time
from typing import Optional

from Core.brain_engine import MarkusBrain
from Core.memory_vault import MarkusMemory
from features.router import MarkusRouter
from speech.listen_layer import MarkusEar
from speech.voice_layer import MarkusVoice
from sysutils.guardian import MarkusGuardian
from sysutils.pipeline_tracker import tracker
from sysutils.terminal import print_banner, safe_print


class MarkusCore:
    """
    Central Asynchronous Engine Orchestration Controller.
    Coordinates all decoupled subsystems via non-blocking producer-consumer queues.
    """

    def __init__(self, creator_name: str = "Sarthak"):
        self.creator_name = creator_name

        print_banner()

        # 1. Initialize Guardian Layer (Resource Monitor & Safety)
        self.guardian = MarkusGuardian()
        headroom = self.guardian.check_system_headroom()
        safe_print(f"[Guardian 🛡️] System Check: Free RAM = {headroom['free_ram_mb']} MB | GPU = {headroom['gpu']['device']}")

        # 2. Initialize Memory Vault (Dual-Bank ChromaDB)
        safe_print("[Core ⚙️] Initializing Dual-Bank ChromaDB Memory Vault...")
        self.memory = MarkusMemory()

        # 3. Initialize Cognitive Router (Native System Tools ahead of LLM)
        safe_print("[Core ⚙️] Initializing Cognitive Intent Router...")
        self.router = MarkusRouter()

        # 4. Initialize Brain Engine (GGUF LLM Token Streamer)
        safe_print("[Core ⚙️] Initializing Brain Engine (Qwen-2.5-1.5B GGUF)...")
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
        safe_print(f"\nMarkus Core Online. Standing by for {self.creator_name}.\n")

        # Initial Startup Greeting
        self._boot_greeting()

    def _boot_greeting(self):
        """Greets Sarthak upon startup using time-based context."""
        hour = time.localtime().tm_hour
        if 5 <= hour < 12:
            greeting = f"Good morning, {self.creator_name}. All systems calibrated and ready."
        elif 12 <= hour < 17:
            greeting = f"Good afternoon, {self.creator_name}. Standing by for your instructions."
        elif 17 <= hour < 22:
            greeting = f"Good evening, {self.creator_name}. Markus is active and at your command."
        else:
            greeting = f"Burning the midnight oil, {self.creator_name}? I am right here with you."

        safe_print(f"Markus: {greeting}")
        try:
            self.voice.speak(greeting)
        except Exception:
            pass

    def _on_listening_state_change(self, is_listening: bool):
        """Callback for STT listening state updates."""
        if is_listening:
            safe_print("[READY 🟢] Listening...", end="\n")
        else:
            safe_print("[SLEEP 💤] Standby mode.", end="\n")

    def _on_speech_heard(self, transcript: str):
        """
        Non-blocking dispatch routing user speech:
          1. Cognitive Router (bypasses LLM for native metrics/status)
          2. Memory RAG Context Injection
          3. Brain Stream -> Voice Synthesis
          4. Asynchronous Transaction Logging
        """
        clean_transcript = transcript.strip()
        if not clean_transcript:
            return

        # 1. Pause microphone capture during execution
        self.ear.pause()

        # Check Guardian system headroom before heavy reasoning
        headroom = self.guardian.check_system_headroom()
        if not headroom["safe"]:
            self.guardian.handle_memory_pressure()

        try:
            # 2. Fast Intent & Native System Tool / Search Routing
            route_dest, tool_result = self.router.route(clean_transcript)

            if route_dest == "TOOL" and tool_result:
                # Local system tool handled query directly: speak result immediately
                safe_print(f"Markus [Native Metric]: {tool_result}")
                self.voice.speak(tool_result)
                self.memory.record_interaction_async(clean_transcript, tool_result)
                return

            if route_dest == "SEARCH" and tool_result:
                search_target, snippets = tool_result
                safe_print(f"[Web Search 🌐] Query: '{search_target}'")
                search_context = (
                    f"\n[Real-Time Web Search Results for '{search_target}']:\n"
                    f"{snippets}\n"
                    f"[End Search Results]\n"
                    f"Instruction: Provide a concise, clear 1 to 2 sentence conversational summary "
                    f"answering Sarthak's search query based on the above search results."
                )
                safe_print("Markus: ", end="", flush=True)
                response_tokens = []

                def search_token_stream():
                    for token in self.brain.stream_cleaned_tokens(
                        f"Search result inquiry: {search_target}",
                        memory_context=search_context,
                    ):
                        sys.stdout.buffer.write(token.encode("utf-8"))
                        sys.stdout.buffer.flush()
                        response_tokens.append(token)
                        yield token

                self.voice.stream_and_play(search_token_stream())
                sys.stdout.buffer.write(b"\n")
                sys.stdout.buffer.flush()

                full_response = "".join(response_tokens).strip()
                if full_response:
                    self.memory.record_interaction_async(clean_transcript, full_response)
                return

            # 3. Conversational Query -> Retrieve Dual-Bank Context
            tracker.step_brain_thinking()
            rag_context = self.memory.retrieve_context(clean_transcript, top_k=2)

            safe_print("Markus: ", end="", flush=True)

            response_tokens = []

            def token_stream_tee():
                """Feeds tokens to stdout and TTS generator simultaneously."""
                for token in self.brain.stream_cleaned_tokens(clean_transcript, memory_context=rag_context):
                    sys.stdout.buffer.write(token.encode("utf-8"))
                    sys.stdout.buffer.flush()
                    response_tokens.append(token)
                    yield token

            # 4. Zero-Latency Voice Streaming
            self.voice.stream_and_play(token_stream_tee())
            sys.stdout.buffer.write(b"\n")
            sys.stdout.buffer.flush()

            full_response = "".join(response_tokens).strip()

            # 5. Background Asynchronous Memory Transaction Logging
            if full_response:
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
    app = MarkusCore()
    app.start()
