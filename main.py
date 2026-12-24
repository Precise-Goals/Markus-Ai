"""
Markus: Autonomous Conversational AI Assistant
===============================================
Copyright (c) 2026 Sarthak. All Rights Reserved.
Licensed under the Sarthak Proprietary & Source-Available License.

Main Orchestrator integrating:
  1. Ear (STT)      : speech/speech_to_text.py (Whisper large-v3-turbo CUDA)
  2. Brain (LLM)    : Core/LLM.py (Qwen-2.5-1.5B GGUF Real-Time Token Streaming)
  3. Voice (TTS)    : speech/text_to_speech.py (Expressive Multilingual Neural Voice)
  4. Memory (RAG)   : Core/memory.py (Local Text Knowledge Base in data/memory.txt)
  5. Features       : features/ (Greetings, Exit, Deep Listening Dictation, Web Search)
  6. System Utils   : sysutils/ (Terminal safe_print, VRAM/RAM flush_system_memory)
"""

import sys
import time

from Core.LLM import MarkusBrain
from Core.memory import get_memory
from features import (
    DeepListeningManager,
    get_dynamic_greeting,
    get_farewell_message,
    is_exit_command,
)
from speech.speech_to_text import ConversationalSTT
from speech.text_to_speech import TextToSpeech
from sysutils import flush_system_memory, print_banner, safe_print, tracker


class MarkusAssistant:
    """Main Markus pipeline orchestrator coordinating speech, brain, and features."""

    def __init__(self, creator_name: str = "Sarthak"):
        self.creator_name = creator_name

        print_banner()

        # Core Engines
        self.tts = TextToSpeech()
        self.brain = MarkusBrain()
        self.memory = get_memory()

        # Modular Features
        self.deep_listener = DeepListeningManager(creator_name=self.creator_name)

        # STT Ear
        self.stt = ConversationalSTT(
            on_listening=self._on_listening,
            on_heard=self._on_speech_heard,
            on_sleep=self._on_sleep,
        )

        # Startup Greeting
        self._initial_greeting()

    def _initial_greeting(self):
        """Greets creator dynamically using MarkusBrain according to current time and date."""
        greeting = get_dynamic_greeting(brain=self.brain, name=self.creator_name)
        safe_print(f"Markus: {greeting}")
        try:
            self.tts.speak(greeting)
        except Exception:
            pass

    def _on_listening(self):
        """Callback when STT is active and listening."""
        print("Listening...", flush=True)

    def _on_sleep(self):
        """Callback when STT enters sleep state after blank pauses."""
        print("[Sleeping... Press any key to listen]", flush=True)

    def _on_speech_heard(self, user_text: str):
        """
        Routes verified speech through pipeline features:
          1. Deep Listening session / trigger
          2. Goodbye / Exit command
          3. Explicit Memory / Note trigger
          4. Brain LLM conversation with RAG context
        """
        clean_text = user_text.strip()
        if not clean_text:
            return

        # -------------------------------------------------------------
        # Feature 1: Deep Listening / Long Dictation
        # -------------------------------------------------------------
        dl_result = self.deep_listener.handle_input(clean_text, self.memory, self.stt)
        if dl_result:
            action = dl_result.get("action")
            if action in ("START", "CONCLUDE"):
                msg = dl_result["spoken_message"]
                safe_print(f"Markus: {msg}")
                self.tts.speak(msg)
                flush_system_memory(hard_exit=False)
                time.sleep(0.15)
                self.stt.resume_listening()
            elif action == "BUFFER":
                count = dl_result["buffer_count"]
                safe_print(f"[Listening carefully... segment {count} recorded, continue speaking]")
            return

        # Mute STT during response generation and playback
        self.stt.pause_listening()

        try:
            # ---------------------------------------------------------
            # Feature 2: Goodbye / Exit Command
            # ---------------------------------------------------------
            if is_exit_command(clean_text):
                farewell = get_farewell_message(self.creator_name)
                safe_print(f"Markus: {farewell}")
                self.tts.speak(farewell)
                self.shutdown()
                return

            # ---------------------------------------------------------
            # Feature 3: Memory / Note Taking
            # ---------------------------------------------------------
            note_content = self.memory.check_and_extract_memory_trigger(clean_text)
            if note_content:
                self.memory.save_memory(note_content)
                confirm = f"Got it {self.creator_name}, I've noted that down for you. I will remember that!"
                safe_print(f"Markus: {confirm}")
                self.tts.speak(confirm)
                return

            # ---------------------------------------------------------
            # Feature 4: Brain LLM Conversational Query (RAG-infused)
            # ---------------------------------------------------------
            self._process_query_streaming(clean_text)

        except Exception as e:
            print(f"\n[Error processing query: {e}]", flush=True)
        finally:
            # Perform quick RAM sweep and resume ear only after complete turn
            flush_system_memory(hard_exit=False)
            time.sleep(0.15)
            self.stt.resume_listening()

    def _process_query_streaming(self, query: str):
        """Streams LLM tokens to stdout and TTS sentence streamer."""
        tracker.step_brain_thinking()
        print("Markus: ", end="", flush=True)

        def token_generator():
            for token in self.brain.stream_chat(query):
                sys.stdout.buffer.write(token.encode("utf-8"))
                sys.stdout.buffer.flush()
                yield token

        self.tts.speak_stream(token_generator())
        sys.stdout.buffer.write(b"\n")
        sys.stdout.buffer.flush()

    def shutdown(self):
        """Complete memory flush and process exit."""
        flush_system_memory(brain=self.brain, stt=self.stt, tts=self.tts, hard_exit=True)

    def stop(self):
        """Clean shutdown of background services."""
        flush_system_memory(brain=self.brain, stt=self.stt, tts=self.tts, hard_exit=False)

    def run(self):
        """Starts the Markus voice loop."""
        try:
            self.stt.start()
        except (KeyboardInterrupt, SystemExit):
            pass
        finally:
            self.stop()
            print("\nMarkus has stopped cleanly. Goodbye!")


if __name__ == "__main__":
    from config import adopt_old_data
    from markus_core import MarkusCore

    def show(kind, value):
        if kind in ("heard", "answer", "error"):
            safe_print(f"{'You' if kind == 'heard' else 'Markus'}: {value}")
        elif kind == "bye":
            app.shutdown()

    adopt_old_data()
    app = MarkusCore(show)
    app.start()
