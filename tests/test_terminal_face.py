import io
import types
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import numpy as np

from features import terminal_face
from features.terminal_face import Conversation, compose, edit, room_for_face


class TerminalFaceTest(unittest.TestCase):
    def setUp(self):
        self.talk = Conversation("Luna", "Asha")

    def play(self, *events):
        for event in events:
            self.talk.on_event(*event)

    def test_words_grow_into_one_answer(self):
        self.play(("heard", "hello"), ("state", "THINKING"), ("mood", "happy"), ("word", "Hi "), ("word", "Asha."),
                  ("answer", "Hi Asha."), ("state", "STANDBY"), ("heard", "bye"), ("word", "Bye."))
        self.assertEqual(self.talk.text(40), ["Asha: hello", "Luna: Hi Asha.", "Asha: bye", "Luna: Bye."])
        self.assertEqual((self.talk.mood, self.talk.answers), ("happy", 2))

    def test_the_mouth_follows_the_voice_but_not_the_microphone(self):
        self.play(("state", "LISTENING"), ("level", 0.9))
        self.assertEqual(self.talk.level, 0.0)
        self.play(("state", "SPEAKING"), ("level", 0.4))
        self.assertEqual(self.talk.level, 0.4)
        self.play(("state", "LISTENING"))
        self.assertEqual(self.talk.level, 0.0)

    def test_every_row_fits(self):
        self.play(("heard", "why " * 60), ("word", "because " * 60), ("error", "The internet is gone."))
        for width, height, face in ((60, 30, ["#" * 32] * 16), (40, 12, [])):
            rows = compose(face, 32, self.talk, "typing " * 20, width, height)
            self.assertEqual(len(rows), height)
            self.assertLess(max(map(len, rows)), width)
            self.assertIn("! The internet is gone.", rows[-2])
            self.assertTrue(rows[-1].endswith("typing "))

    def test_the_first_start_takes_a_while_and_says_so(self):
        self.play(("state", "STANDBY"))
        self.assertEqual(self.talk.status, "waking up")
        self.play(("word", "Hello."), ("answer", "Hello."))
        self.assertEqual(self.talk.status, "resting")

    def test_nothing_can_move_the_cursor(self):
        self.play(("heard", "a\x1b[2Jb"), ("word", "one\ntwo\r"))
        self.assertEqual(self.talk.text(40), ["Asha: a [2Jb", "Luna: one two"])

    def test_the_face_leaves_room_for_the_talk(self):
        for width, height in ((80, 25), (120, 30), (200, 60), (40, 60), (60, 20)):
            rows = room_for_face(width, height)
            self.assertTrue(rows == 0 or 16 <= rows <= min(46, height - 9, (width - 1) // 2), (width, height))
        self.assertEqual((room_for_face(80, 25), room_for_face(60, 20)), (16, 0))

    def test_typing(self):
        typed = ""
        for key in "namx\bas\x1bते":
            typed = edit(typed, key)
        self.assertEqual(typed, "namasते")
        self.assertEqual(edit("क्", "\u200d"), "क्\u200d")

    def test_a_whole_conversation(self):
        """The real loop, with a stand-in for the core, the avatar and the terminal."""
        closed = []

        class Core:
            def __init__(self, on_event, hear, speak):
                self.on_event = on_event

            def start(self):
                self.on_event("word", "Hello.")
                self.on_event("answer", "Hello.")
                print("noise from another part")

            def respond(self, text):
                for event in (("heard", text), ("word", "Bye."), ("answer", "Bye."), ("bye", "")):
                    self.on_event(*event)

            def shutdown(self):
                closed.append("core")

        def renderer(name, size):
            return types.SimpleNamespace(set_mood=lambda mood: None, gesture=lambda: None,
                                         frame=lambda seconds, mouth: np.zeros((64, 64, 4), np.uint8),
                                         close=lambda: closed.append("face"))

        keys = iter(["b", "y", "e", "\r"])
        out = io.StringIO()
        with patch("PyQt6.QtGui.QGuiApplication"), patch("features.avatar.AvatarRenderer", renderer), \
                patch.object(terminal_face.Screen, "size", return_value=(80, 30)), \
                patch.object(terminal_face, "_keys", lambda: [key] if (key := next(keys, "")) else []), \
                redirect_stdout(out):
            terminal_face.run(Core, hear=False)
        self.assertEqual(closed, ["core", "face"])
        self.assertNotIn("noise", out.getvalue())
        ending = out.getvalue().split("\x1b[?1049l")[1]
        self.assertTrue(ending.endswith("You: bye\nMarkus: Bye.\n"), ending)


if __name__ == "__main__":
    unittest.main()
