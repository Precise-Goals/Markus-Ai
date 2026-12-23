import threading
import unittest

from speech.voice_layer import MarkusVoice


def broken_answer():
    yield "Hello. "
    raise RuntimeError("the model stopped")


class VoiceTest(unittest.TestCase):
    def test_failed_answer_leaves_no_thread(self):
        before = threading.active_count()
        with self.assertRaises(RuntimeError):
            MarkusVoice().stream_and_play(broken_answer())
        self.assertEqual(threading.active_count(), before)
