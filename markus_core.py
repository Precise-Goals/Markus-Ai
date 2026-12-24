"""Runs the conversation: hears, picks a tool, answers, speaks and remembers.

The window and the terminal both use this class and draw what on_event reports:

  state   STANDBY, LISTENING, THINKING or SPEAKING
  heard   what the user said
  word    the next piece of the answer
  level   how loud the voice (or, while listening, the microphone) is, 0 to 1
  answer  the complete answer
"""

import threading
import time

import settings
from Core.brain_engine import MarkusBrain
from Core.memory_vault import MarkusMemory
from Core.tools import Result, ToolError, run
from features.apps import chosen
from features.greetings import greeting
from speech.listen_layer import MarkusEar
from speech.voice_layer import MarkusVoice
from sysutils import safe_print


class MarkusCore:
    def __init__(self, on_event=lambda kind, value: None):
        self.on_event = on_event
        self.brain = MarkusBrain()
        self.voice = MarkusVoice(on_level=lambda level: self.on_event("level", level))
        self.memory = self.ear = None
        self._state = ""
        self._closing = False

    # ---- starting and stopping ----------------------------------------------

    def start(self):
        """Load everything, say hello, then listen until shutdown() is called."""
        self._set_state("STANDBY")
        parts = [threading.Thread(target=part, daemon=True) for part in (self._load_memory, self._load_ear)]
        for part in (*parts, threading.Thread(target=self._wake_model, daemon=True)):
            part.start()
        s = settings.load()
        self._deliver([greeting(s, time.localtime().tm_hour)])
        for part in parts:
            part.join()
        if not self._closing:  # it may have been closed while loading
            self.ear.start()  # returns when the ear is stopped
        self._set_state("STANDBY")

    def _wake_model(self):
        """Load the model and let it read the list of tools during the greeting. The first answer needs both."""
        self.brain.choose_tool("hello")

    def _load_memory(self):
        self.memory = MarkusMemory()

    def _load_ear(self):
        self.ear = MarkusEar(
            on_transcript=self.respond,
            on_listening_state=lambda on: self._set_state("LISTENING" if on else "STANDBY"),
            on_level=lambda level: self._state == "LISTENING" and self.on_event("level", level),
        )

    def shutdown(self):
        """Stop talking and listening, and free the graphics memory."""
        self._closing = True
        for part in (self.ear, self.voice):
            if part:
                part.stop()
        self.brain.close()

    # ---- one exchange -------------------------------------------------------

    def respond(self, text: str):
        """Answer what the user said."""
        text = " ".join(text.split())
        if not text or self._closing:
            return
        self.ear.pause()
        self.on_event("heard", text)
        try:
            self._set_state("THINKING")
            self._answer(text)
        except Exception as e:
            safe_print(f"[Core Error]: {e}")
        finally:
            self.ear.resume()  # reports LISTENING

    def _answer(self, text: str):
        app = chosen(text)  # the answer to "Did you mean A or B?"
        tool, argument = ("open_app", app) if app else self.brain.choose_tool(text)
        try:
            result = run(tool, argument)
        except ToolError as e:
            result = Result(say=str(e))
        if result.say:
            self.brain.note(text, result.say)
            self._deliver([result.say])
            return
        context = result.context
        if tool == "chat":
            context = self.memory.retrieve_context(text, top_k=2)
        said = self._deliver(self.brain.answer(text, context, picture=result.picture))
        # Only talk is remembered: the screen can show secrets, and strangers write the web.
        if tool == "chat" and said:
            self.memory.record_interaction_async(text, said)

    def _deliver(self, pieces) -> str:
        """Show and speak the answer piece by piece. Returns the whole text."""
        said = []
        self._set_state("SPEAKING")

        def words():
            for piece in pieces:
                said.append(piece)
                self.on_event("word", piece)
                yield piece

        self.voice.stream_and_play(words())
        answer = "".join(said).strip()
        self.on_event("answer", answer)
        return answer

    # ---- reporting ----------------------------------------------------------

    def _set_state(self, state: str):
        if state != self._state:
            self._state = state
            self.on_event("state", state)
