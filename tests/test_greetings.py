import unittest

from features.greetings import is_exit_command


class ExitTest(unittest.TestCase):
    def test_goodbyes(self):
        for text in ("Bye, Markus!", "goodbye", "Quit.", "chalo bye"):
            self.assertTrue(is_exit_command(text), text)

    def test_sentences_that_only_start_like_one(self):
        for text in ("quite a nice day", "exit strategies for a startup", "bye bye is a song"):
            self.assertFalse(is_exit_command(text), text)
