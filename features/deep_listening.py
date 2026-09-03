"""
Markus Deep Listening & Long Dictation Feature
==============================================
Manages uninterrupted recording of long explanations:
  1. Triggered by 'Listen carefully' at start of query.
  2. Disables turn auto-stopping and auto-sleeping.
  3. Buffers multi-clause, multi-turn thoughts.
  4. Concludes on 'remember that don't forget it', committing the entire
     dictation to persistent text memory.
"""

import re
from typing import Any, Dict, Optional

# Start Trigger: "Listen carefully", "Markus listen carefully", etc.
DEEP_LISTEN_START_REGEX = re.compile(
    r"^(?:markus[, ]*)?(?:please )?listen carefully(?:[,: ]*)?", re.IGNORECASE
)

# Conclusion Trigger: "remember that don't forget it", "remember that", etc.
CONCLUSION_REGEX = re.compile(
    r"(?:remember\s+(?:that|this)(?:[, ]*(?:and\s+)?(?:don'?t|do\s+not)\s+forg[eo]t(?:\s+it)?)?|(?:don'?t|do\s+not)\s+forg[eo]t(?:\s+it)?)",
    re.IGNORECASE,
)


class DeepListeningManager:
    """Manages state and processing for deep listening sessions."""

    def __init__(self, creator_name: str = "Sarthak"):
        self.creator_name = creator_name
        self.active: bool = False
        self.buffer: list = []

    def handle_input(self, text: str, memory_engine: Any, stt_engine: Any) -> Optional[Dict[str, Any]]:
        """
        Processes an incoming speech segment.
        Returns a dict with action details if deep listening handled it, or None if normal query.

        Actions:
          - 'START'    : Dictation started
          - 'BUFFER'   : Segment added to buffer (no response)
          - 'CONCLUDE' : Dictation finalized and saved
        """
        clean = text.strip()

        # -------------------------------------------------------------
        # 1. Currently Active Deep Listening Session
        # -------------------------------------------------------------
        if self.active:
            conc_match = CONCLUSION_REGEX.search(clean)
            if conc_match:
                # Conclude session
                stt_engine.pause_listening()
                pre_conc = clean[:conc_match.start()].strip().strip(",. ")
                if pre_conc:
                    self.buffer.append(pre_conc)

                full_dictation = " ".join(self.buffer).strip()
                if full_dictation:
                    memory_engine.save_memory(full_dictation)

                self.active = False
                self.buffer = []
                stt_engine.set_deep_listening(False)

                msg = (
                    f"I have listened carefully and saved everything to my memory, {self.creator_name}. "
                    "I will not forget it!"
                )
                return {
                    "action": "CONCLUDE",
                    "spoken_message": msg,
                    "saved_text": full_dictation,
                }
            else:
                # Buffer segment and keep listening
                self.buffer.append(clean)
                return {
                    "action": "BUFFER",
                    "buffer_count": len(self.buffer),
                }

        # -------------------------------------------------------------
        # 2. Check for "Listen carefully" Start Trigger
        # -------------------------------------------------------------
        start_match = DEEP_LISTEN_START_REGEX.search(clean)
        if start_match:
            remaining = clean[start_match.end():].strip().strip(",: ")

            # Check if conclusion was in the exact same single utterance
            conc_match = CONCLUSION_REGEX.search(remaining)
            if conc_match:
                stt_engine.pause_listening()
                single_dictation = remaining[:conc_match.start()].strip().strip(",. ")
                if single_dictation:
                    memory_engine.save_memory(single_dictation)

                msg = (
                    f"I have listened carefully and noted that down in my memory, {self.creator_name}. "
                    "I will not forget it!"
                )
                return {
                    "action": "CONCLUDE",
                    "spoken_message": msg,
                    "saved_text": single_dictation,
                }
            else:
                # Activate deep listening mode
                self.active = True
                self.buffer = []
                stt_engine.set_deep_listening(True)

                if remaining:
                    self.buffer.append(remaining)

                stt_engine.pause_listening()
                msg = f"I am listening carefully, {self.creator_name}. Take your time, I will not interrupt."
                return {
                    "action": "START",
                    "spoken_message": msg,
                }

        return None
