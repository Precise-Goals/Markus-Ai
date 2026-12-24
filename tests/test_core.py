import unittest
from unittest.mock import DEFAULT, patch

import markus_core
from Core.tools import Result, ToolError


class CoreTest(unittest.TestCase):
    def setUp(self):
        parts = patch.multiple(markus_core, MarkusBrain=DEFAULT, MarkusVoice=DEFAULT, MarkusMemory=DEFAULT,
                               MarkusEar=DEFAULT, safe_print=DEFAULT)
        parts.start()
        self.addCleanup(parts.stop)
        self.events = []
        self.core = markus_core.MarkusCore(lambda *event: self.events.append(event))
        self.core.brain.choose_tool.return_value = ("chat", "")
        self.core.brain.answer.side_effect = self.answer
        self.core.voice.stream_and_play.side_effect = list
        self.core._load_memory()
        self.core._load_ear()
        self.core.memory.retrieve_context.return_value = "old talk"

    def answer(self, text, context="", picture=b""):
        self.asked = (text, context, picture)
        yield from ["Hi ", "there."]

    def kinds(self, kind):
        return [value for name, value in self.events if name == kind]

    def test_a_question_is_answered_and_remembered(self):
        self.core.respond("  hello   you ")
        self.assertEqual(self.asked, ("hello you", "old talk", b""))
        self.assertEqual(self.events, [
            ("heard", "hello you"), ("state", "THINKING"), ("state", "SPEAKING"),
            ("word", "Hi "), ("word", "there."), ("answer", "Hi there."),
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

    def test_only_talk_is_remembered(self):
        for tool, result in (("look_at_screen", Result(picture=b"jpeg")), ("web_search", Result(context="news")),
                             ("system_status", Result(say="All is well."))):
            self.core.brain.choose_tool.return_value = (tool, "what is this")
            with patch.object(markus_core, "run", return_value=result):
                self.core.respond("what is this")
        self.assertEqual(self.asked, ("what is this", "news", b""))
        self.core.memory.record_interaction_async.assert_not_called()

    def test_the_microphone_rests_while_markus_answers(self):
        self.core.brain.choose_tool.side_effect = ValueError("boom")
        self.core.respond("hello")
        self.assertEqual([call[0] for call in self.core.ear.method_calls], ["pause", "resume"])

    def test_closing_while_loading_leaves_the_microphone_off(self):
        with patch.object(self.core, "_load_memory", self.core.shutdown), patch.object(self.core, "_load_ear"):
            self.core.start()
        self.core.ear.start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
