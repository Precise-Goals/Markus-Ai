import unittest
from unittest.mock import patch

import settings
from Core import llama_server
from Core.brain_engine import MarkusBrain
from Core.llama_server import EngineError
from tests import test_engine


class BrainTest(unittest.TestCase):
    use = test_engine.EngineTest.use

    def setUp(self):
        settings.DATA_ROOT.mkdir(parents=True, exist_ok=True)
        settings.SETTINGS_FILE.unlink(missing_ok=True)
        self.use()
        for name, value in (("model_list", "[tiny]\n"), ("pick", "tiny")):
            patcher = patch.object(llama_server, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.brain = MarkusBrain()
        self.addCleanup(self.brain.close)

    def sent(self, text="hello", context=""):
        """The messages the model would get."""
        with patch.object(self.brain, "_stream", return_value=iter(())) as stream:
            list(self.brain.answer(text, context))
        return stream.call_args.args[0]

    def test_streams_the_answer(self):
        self.assertTrue("".join(self.brain.answer("hello")).endswith("Hi there."))

    def test_a_new_name_works_from_the_next_sentence(self):
        self.assertIn("You are Markus,", self.sent()[0]["content"])
        settings.update(ai_name="Luna")
        self.assertIn("You are Luna,", self.sent()[0]["content"])

    def test_asks_for_an_answer_in_the_language_of_the_message(self):
        self.assertIn("in Devanagari", self.sent("कहानी सुनाओ")[-1]["content"])
        self.assertIn("Hindi, written in Latin letters", self.sent("Kahani sunao!")[-1]["content"])
        for english in ("Tell me a joke.", "What is the main reason?", "He is a mere child, go to him"):
            self.assertIn("in English", self.sent(english)[-1]["content"])

    def test_problems_are_not_silent(self):
        for said, reason in (("fail", "out of video memory"), ("break", "out of video memory"),
                             ("nothing", "gave no answer")):
            with self.assertRaisesRegex(EngineError, reason):
                list(self.brain.answer(said))
