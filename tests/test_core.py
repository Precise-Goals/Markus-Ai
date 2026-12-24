import unittest
from unittest.mock import DEFAULT, patch

import markus_core
from Core.tools import Result


class CoreTest(unittest.TestCase):
    def setUp(self):
        parts = patch.multiple(markus_core, MarkusMemory=DEFAULT, MarkusBrain=DEFAULT, MarkusVoice=DEFAULT,
                               MarkusEar=DEFAULT, safe_print=DEFAULT, print_banner=DEFAULT)
        parts.start()
        self.addCleanup(parts.stop)
        self.events = []
        self.core = markus_core.MarkusCore(lambda *event: self.events.append(event))
        self.core.brain.choose_tool.return_value = ("chat", "")
        self.core.brain.answer.side_effect = lambda *said, picture=b"": iter(["Hi ", "there."])
        self.core.voice.stream_and_play.side_effect = list

    def test_the_greeting_is_reported(self):
        self.assertEqual([kind for kind, _ in self.events], ["state", "answer"])

    def test_an_exchange_is_reported(self):
        self.events.clear()
        self.core._on_speech_heard(" hello ")
        self.assertEqual(self.events, [
            ("heard", "hello"), ("state", "THINKING"), ("state", "SPEAKING"), ("answer", "Hi there."),
        ])

    def test_a_tool_that_already_answers_is_reported(self):
        self.events.clear()
        with patch.object(markus_core, "run", return_value=Result(say="Opening Notepad.")):
            self.core._on_speech_heard("open notepad")
        self.assertEqual(self.events[-2:], [("state", "SPEAKING"), ("answer", "Opening Notepad.")])
        self.core.brain.answer.assert_not_called()

    def test_the_microphone_is_reported(self):
        self.events.clear()
        self.core._on_listening_state_change(True)
        self.core._on_listening_state_change(False)
        self.assertEqual(self.events, [("state", "LISTENING"), ("state", "STANDBY")])


if __name__ == "__main__":
    unittest.main()
