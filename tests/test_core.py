import threading
import time
import unittest
from unittest.mock import MagicMock, patch

import markus_core
import settings
from Core.llama_server import EngineError
from Core.tools import Result, ToolError
from speech.voice_layer import VoiceError


class FakeVoice:
    """Speaks by collecting the text; can be told to fail, or to wait until it is stopped."""

    def __init__(self):
        self.spoken, self.fail, self.wait = [], False, False
        self.started, self.stopped = threading.Event(), threading.Event()

    def stream_and_play(self, pieces):
        stopped = self.stopped
        for piece in pieces:
            self.spoken.append(piece)
            self.started.set()
            if self.wait:
                stopped.wait(5)
        if self.fail:
            raise VoiceError("I can't speak right now.")

    def stop(self):
        self.stopped.set()
        self.stopped = threading.Event()


class CoreTest(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.core = markus_core.MarkusCore(lambda *event: self.events.append(event), hear=False, speak=False)
        self.core.brain = MagicMock()
        self.core.brain.choose_tool.return_value = ("chat", "")
        self.core.brain.answer.side_effect = self.answer
        self.core.memory = MagicMock()
        self.core.memory.retrieve_context.return_value = "old talk"

    def answer(self, text, context="", on_mood=lambda mood: None, picture=b""):
        self.asked = (text, context, picture)
        on_mood("happy")
        yield from ["Hi ", "there."]

    def kinds(self, kind):
        return [value for name, value in self.events if name == kind]

    def test_a_typed_question_is_answered_and_remembered(self):
        self.core.respond("  hello   you ")
        self.assertEqual(self.asked, ("hello you", "old talk", b""))
        self.assertEqual(self.events, [
            ("heard", "hello you"), ("state", "THINKING"), ("mood", "happy"), ("state", "SPEAKING"),
            ("word", "Hi "), ("word", "there."), ("answer", "Hi there."), ("state", "STANDBY"),
        ])
        self.core.memory.record_interaction_async.assert_called_once_with("hello you", "Hi there.")

    def test_a_tool_with_a_finished_sentence_needs_no_model(self):
        self.core.brain.choose_tool.return_value = ("open_app", "notepad")
        with patch.object(markus_core, "run", return_value=Result(say="Opening Notepad.")) as run:
            self.core.respond("open notepad")
        run.assert_called_once_with("open_app", "notepad")
        self.core.brain.answer.assert_not_called()
        self.core.brain.note.assert_called_once_with("open notepad", "Opening Notepad.")
        self.assertEqual(self.kinds("answer"), ["Opening Notepad."])

    def test_a_tool_that_cannot_do_it_says_why(self):
        self.core.brain.choose_tool.return_value = ("open_app", "blender")
        with patch.object(markus_core, "run", side_effect=ToolError("Blender is blocked.")):
            self.core.respond("open blender")
        self.assertEqual(self.kinds("answer"), ["Blender is blocked."])

    def test_the_answer_to_which_app_opens_it(self):
        with patch.object(markus_core, "chosen", return_value="Excel"), \
                patch.object(markus_core, "run", return_value=Result(say="Opening Excel.")) as run:
            self.core.respond("the second one")
        run.assert_called_once_with("open_app", "Excel")
        self.core.brain.choose_tool.assert_not_called()

    def test_looking_at_the_screen_is_shown(self):
        self.core.brain.choose_tool.return_value = ("look_at_screen", "what is this")
        with patch.object(markus_core, "run", return_value=Result(picture=b"jpeg")):
            self.core.respond("what is this")
        self.assertEqual(self.asked[2], b"jpeg")
        self.assertEqual(self.kinds("state"), ["THINKING", "LOOKING", "SPEAKING", "STANDBY"])

    def test_speaking_starts_with_the_first_sound(self):
        self.core._voice_level(0.0)
        self.core._voice_level(0.4)
        self.core._voice_level(0.0)
        self.assertEqual(self.events, [("level", 0.0), ("state", "SPEAKING"), ("level", 0.4), ("level", 0.0)])

    def test_only_talk_is_remembered(self):
        for tool, result in (("look_at_screen", Result(picture=b"jpeg")), ("web_search", Result(context="news")),
                             ("system_status", Result(say="All is well."))):
            self.core.brain.choose_tool.return_value = (tool, "what is this")
            with patch.object(markus_core, "run", return_value=result):
                self.core.respond("what is this")
        self.assertEqual(self.asked, ("what is this", "news", b""))
        self.core.memory.record_interaction_async.assert_not_called()

    def test_a_new_message_interrupts_the_answer(self):
        voice = self.core.voice = FakeVoice()
        voice.wait = True
        first = threading.Thread(target=self.core.respond, args=("tell me a story",), daemon=True)
        first.start()
        self.assertTrue(voice.started.wait(5))
        voice.wait = False
        self.core.respond("stop, what time is it")
        first.join(5)
        self.assertFalse(first.is_alive())
        self.assertEqual(self.kinds("heard"), ["tell me a story", "stop, what time is it"])
        self.assertEqual(self.kinds("answer"), ["Hi", "Hi there."])

    def test_the_microphone_rests_while_markus_answers(self):
        self.core.ear = MagicMock()
        self.core.brain.choose_tool.side_effect = ValueError("boom")
        self.core.respond("hello")
        self.assertEqual([call[0] for call in self.core.ear.method_calls], ["pause", "resume"])
        self.assertEqual(self.kinds("error"), ["Something went wrong: boom"])

    def test_an_engine_problem_is_shown_and_spoken(self):
        voice = self.core.voice = FakeVoice()
        self.core.brain.choose_tool.side_effect = EngineError("The AI engine stopped.")
        self.core.respond("hello")
        self.assertEqual(self.kinds("error"), ["The AI engine stopped."])
        self.assertEqual(self.kinds("mood"), ["sad"])
        self.assertEqual(voice.spoken, ["The AI engine stopped."])
        self.core.brain.choose_tool.side_effect = None
        self.core.respond("hello")
        self.assertEqual(self.kinds("answer"), ["Hi there."])

    def test_the_answer_still_appears_when_the_voice_fails(self):
        self.core.voice = FakeVoice()
        self.core.voice.fail = True
        self.core.respond("hello")
        self.assertEqual(self.kinds("answer"), ["Hi there."])
        self.assertEqual(self.kinds("error"), ["I can't speak right now."])

    def test_a_start_with_everything_broken_still_answers(self):
        self.core.hear = True
        self.core.brain.choose_tool.side_effect = EngineError("No engine.")
        with patch.object(settings, "problem", return_value="The settings file is damaged."), \
                patch("Core.memory_vault.MarkusMemory", side_effect=OSError("disk")), \
                patch("speech.listen_layer.MarkusEar", side_effect=OSError("no device")):
            self.core.start()
            while len(self.kinds("error")) < 4:  # the model loads beside the greeting
                time.sleep(0.01)
        self.core.brain.choose_tool.side_effect = None
        self.assertCountEqual(self.kinds("error"), [
            "No engine.", "The settings file is damaged.", "I can't open my memory of past conversations (disk).",
            "I can't hear you (no device). You can still type to me.",
        ])
        self.core.respond("hello")
        self.assertEqual(self.kinds("answer")[-1], "Hi there.")

    def test_problems_of_the_microphone_arrive(self):
        self.core.hear = True
        with patch("speech.listen_layer.ConversationalSTT") as stt:
            self.core._load_ear()
        stt.call_args.kwargs["on_problem"]("The microphone is gone.")
        self.assertEqual(self.kinds("error"), ["The microphone is gone."])

    def test_goodbye_ends_the_session(self):
        settings.update(username="Asha")
        self.addCleanup(settings.update, username="")
        self.core.respond("Okay, bye Markus!")
        self.assertEqual(self.kinds("answer"), ["Bye, Asha. Talk to you soon."])
        self.assertEqual(self.events[-2:], [("bye", ""), ("state", "STANDBY")])
        self.core.brain.choose_tool.assert_not_called()

    def test_closing_is_quiet(self):
        self.core.brain.choose_tool.side_effect = lambda text: self.core.shutdown() or 1 / 0
        self.core.respond("hello")
        self.assertEqual(self.kinds("error"), [])
        self.core.brain.close.assert_called_once()

    def test_closing_while_loading_leaves_the_microphone_off(self):
        self.core.ear = MagicMock()
        with patch.object(self.core, "_load_memory", self.core.shutdown):
            self.core.start()
        self.core.ear.start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
