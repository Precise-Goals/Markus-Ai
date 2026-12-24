import threading
import unittest
from unittest.mock import MagicMock, patch

import markus_core
from Core.tools import Result, ToolError


class FakeVoice:
    """Speaks by collecting the text; can be told to wait until it is stopped."""

    def __init__(self):
        self.spoken, self.wait = [], False
        self.started, self.stopped = threading.Event(), threading.Event()

    def stream_and_play(self, pieces):
        stopped = self.stopped
        for piece in pieces:
            self.spoken.append(piece)
            self.started.set()
            if self.wait:
                stopped.wait(5)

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

    def test_closing_while_loading_leaves_the_microphone_off(self):
        self.core.ear = MagicMock()
        with patch.object(self.core, "_load_memory", self.core.shutdown):
            self.core.start()
        self.core.ear.start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
