import threading
import time
import unittest

import numpy as np

from speech.speech_to_text import CHUNK_SIZE, ConversationalSTT


def make_ear(**callbacks):
    quiet = {"on_listening": lambda: None, "on_heard": lambda text: None, "on_sleep": lambda: None}
    ear = ConversationalSTT(**{**quiet, **callbacks})
    ear.running = True
    return ear


def run_until(ear, worker, done):
    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    deadline = time.time() + 5
    while not done() and time.time() < deadline:
        time.sleep(0.01)
    ear.running = False
    thread.join(5)


class HearingTest(unittest.TestCase):
    def test_voice_detector_cannot_change_the_recording(self):
        ear = make_ear()

        def detector_that_overwrites(audio):
            audio[:] = 0
            return np.array([0.99])

        ear.vad_model = detector_that_overwrites
        spoken = np.full((CHUNK_SIZE, 1), 0.5, dtype=np.float32)
        ear.audio_queue.put(spoken)
        run_until(ear, ear._process_audio_loop, lambda: ear.speech_chunks)
        np.testing.assert_array_equal(ear.speech_chunks[-1], spoken.flatten())
