"""Runs the conversation: hears, picks a tool, answers, speaks and remembers.

The window and the terminal both use this class and draw what on_event reports:

  state   STANDBY, LISTENING, THINKING, LOOKING or SPEAKING
  heard   what the user said or typed
  mood    one of features.persona.MOODS, before the first word
  word    the next piece of the answer
  level   how loud the voice (or, while listening, the microphone) is, 0 to 1
  answer  the complete answer
  error   one sentence about something that went wrong
  bye     the user said goodbye
"""

import threading
import time
from contextlib import suppress

import settings
from Core.brain_engine import MarkusBrain
from Core.llama_server import EngineError
from Core.tools import Result, ToolError, run
from features.apps import chosen
from features.greetings import farewell, greeting, is_exit_command


class MarkusCore:
    def __init__(self, on_event=lambda kind, value: None, hear=True, speak=True):
        self.on_event = on_event
        self.hear, self.speak = hear, speak
        self.brain = MarkusBrain()
        self.memory = self.voice = self.ear = None
        self._turn = threading.Lock()
        self._waiting = []  # messages that arrived during an answer, which ends because of them
        self._state = ""
        self._closing = False
        if speak:
            from speech.voice_layer import MarkusVoice

            self.voice = MarkusVoice(on_level=self._voice_level)

    # ---- starting and stopping ----------------------------------------------

    def start(self):
        """Load everything, say hello, then listen until shutdown() is called."""
        self._set_state("STANDBY")
        if settings.problem():
            self._error(settings.problem())
        parts = [threading.Thread(target=part, daemon=True) for part in (self._load_memory, self._load_ear)]
        for part in (*parts, threading.Thread(target=self._wake_model, daemon=True)):
            part.start()
        s = settings.load()
        with self._turn:
            self._deliver([greeting(s, time.localtime().tm_hour)])
        for part in parts:
            part.join()
        if self.ear and not self._closing:  # it may have been closed while loading
            try:
                self.ear.start()  # returns when the ear is stopped
            except Exception as e:
                self.ear = None  # else it would seem to listen after the next answer
                self._error(f"I can't use the microphone ({e}). You can still type to me.")
        self._set_state("STANDBY")

    def _wake_model(self):
        """Load the model and let it read the list of tools during the greeting. The first answer needs both."""
        try:
            self.brain.choose_tool("hello")
        except EngineError as e:
            self._error(e)

    def _load_memory(self):
        try:
            from Core.memory_vault import MarkusMemory

            self.memory = MarkusMemory()
            if self.memory.problem:
                self._error(self.memory.problem)
        except Exception as e:
            self._error(f"I can't open my memory of past conversations ({e}).")

    def _load_ear(self):
        if not self.hear:
            return
        try:
            from speech.listen_layer import MarkusEar

            self.ear = MarkusEar(
                on_transcript=self.respond,
                on_listening_state=lambda on: self._set_state("LISTENING" if on else "STANDBY"),
                on_level=lambda level: self._state == "LISTENING" and self.on_event("level", level),
                on_problem=self._error,
            )
        except Exception as e:
            self._error(f"I can't hear you ({e}). You can still type to me.")

    def shutdown(self):
        """Stop talking and listening, and free the graphics memory."""
        self._closing = True
        for part in (self.ear, self.voice):
            if part:
                part.stop()
        self.brain.close()

    # ---- one exchange -------------------------------------------------------

    def respond(self, text: str):
        """Answer what the user said or typed. A new message interrupts the current answer."""
        text = " ".join(text.split())
        if not text or self._closing:
            return
        self._waiting.append(text)
        if self.voice:
            self.voice.stop()
        with self._turn:
            self._waiting.remove(text)
            if self.ear:
                self.ear.pause()
            self.on_event("heard", text)
            try:
                if is_exit_command(text):
                    self._deliver([farewell(settings.load())])
                    self.on_event("bye", "")
                    return
                self._set_state("THINKING")
                self._answer(text)
            except EngineError as e:
                self._error(e, aloud=True)
            except Exception as e:
                self._error(f"Something went wrong: {e}")
            finally:
                if self.ear:
                    self.ear.resume()  # reports LISTENING
                else:
                    self._set_state("STANDBY")

    def _answer(self, text: str):
        app = chosen(text)  # the answer to "Did you mean A or B?"
        tool, argument = ("open_app", app) if app else self.brain.choose_tool(text)
        if tool == "look_at_screen":
            self._set_state("LOOKING")
        try:
            result = run(tool, argument)
        except ToolError as e:
            result = Result(say=str(e))
        if result.say:
            self.brain.note(text, result.say)
            self._deliver([result.say])
            return
        context = result.context
        if tool == "chat" and self.memory:
            context = self.memory.retrieve_context(text, top_k=2)
        said = self._deliver(self.brain.answer(
            text, context, on_mood=lambda mood: self.on_event("mood", mood), picture=result.picture,
        ))
        # Only talk is remembered: the screen can show secrets, and strangers write the web.
        if tool == "chat" and self.memory and said:
            self.memory.record_interaction_async(text, said)

    def _deliver(self, pieces) -> str:
        """Show and speak the answer piece by piece. Returns the whole text."""
        said = []

        def words():
            for piece in pieces:
                if self._waiting or self._closing:
                    break
                if not self.voice:
                    self._set_state("SPEAKING")
                said.append(piece)
                self.on_event("word", piece)
                yield piece

        if self.voice:
            from speech.voice_layer import VoiceError

            try:
                self.voice.stream_and_play(words())
            except VoiceError as e:  # the text was still shown in full
                self._error(e)
        else:
            for _ in words():
                pass
        answer = "".join(said).strip()
        self.on_event("answer", answer)
        return answer

    # ---- reporting ----------------------------------------------------------

    def _voice_level(self, level: float):
        if level > 0:
            self._set_state("SPEAKING")  # from the first sound, not from the first word
        self.on_event("level", level)

    def _set_state(self, state: str):
        if state != self._state:
            self._state = state
            self.on_event("state", state)

    def _error(self, problem, aloud=False):
        if self._closing:  # a cut-off answer is expected while closing
            return
        self.on_event("mood", "sad")
        self.on_event("error", str(problem))
        if aloud and self.voice:  # the user may not be looking
            with suppress(Exception):
                self.voice.stream_and_play([str(problem)])
