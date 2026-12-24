import unittest

from features.greetings import HELLOS, greeting, is_exit_command
from features.persona import PERSONAS


class ExitTest(unittest.TestCase):
    def test_goodbyes(self):
        for text in ("Bye, Markus!", "goodbye", "Quit.", "chalo bye", "Bye bye.", "Okay, bye.",
                     "Alvida Markus", "By Markus.", "See you!", "अलविदा।"):
            self.assertTrue(is_exit_command(text), text)

    def test_sentences_that_only_start_like_one(self):
        for text in ("quite a nice day", "exit strategies for a startup", "bye bye is a song"):
            self.assertFalse(is_exit_command(text), text)


class GreetingTest(unittest.TestCase):
    def test_persona_name_and_hour(self):
        s = {"username": "Asha", "persona": "calm"}
        self.assertEqual(greeting(s, 9), "Good morning, Asha. Take your time. I'm listening.")
        self.assertEqual(greeting({**s, "username": ""}, 23), "Up late? Take your time. I'm listening.")
        for hour in range(24):
            greeting(s, hour)

    def test_every_persona_has_a_hello(self):
        self.assertEqual(set(HELLOS), set(PERSONAS))
