import threading
import time
import unittest
from unittest.mock import MagicMock, Mock, patch

import numpy as np

from speech import speech_to_text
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

    def test_the_microphone_level_follows_the_voice_and_ends_at_zero(self):
        levels = []
        ear = make_ear(on_level=levels.append)
        ear.vad_model = lambda audio: np.array([0.0])
        for volume in (0.05, 0.001, 0.05):
            ear.audio_queue.put(np.full((CHUNK_SIZE, 1), volume, dtype=np.float32))
        run_until(ear, ear._process_audio_loop, lambda: len(levels) == 3)
        self.assertEqual([level > 0.3 for level in levels], [True, False, True, False])
        self.assertEqual(levels[-1], 0)

    def test_the_microphone_level_is_zero_while_the_assistant_speaks(self):
        levels = []

        def report(level):
            levels.append(level)
            ear.muted = True
            raise RuntimeError("the window is gone")

        ear = make_ear(on_level=report)
        ear.vad_model = lambda audio: np.array([0.0])
        ear.audio_queue.put(np.full((CHUNK_SIZE, 1), 0.05, dtype=np.float32))
        run_until(ear, ear._process_audio_loop, lambda: len(levels) == 2)
        self.assertEqual((len(levels), levels[-1]), (2, 0))

    def test_hindi_is_never_written_in_urdu_letters(self):
        heard = []
        ear = make_ear(on_heard=heard.append)
        self.addCleanup(setattr, ear.model.transcribe, "side_effect", None)
        ear.model.transcribe.side_effect = lambda audio, language, **options: (
            [MagicMock(text="تم کیسی ہو؟" if language == "en" else "तुम कैसी हो?")], None)
        ear.transcribe_queue.put(np.ones(16000, dtype=np.float32))
        run_until(ear, ear._transcription_worker, lambda: heard)
        self.assertEqual(heard, ["तुम कैसी हो?"])

    def test_a_doubtful_single_word_is_noise(self):
        ear = make_ear()
        for text, sure, heard in ((" झाल", -0.8, ""), (" Alvida.", -0.3, "Alvida."), (" open it", -0.9, "open it")):
            with patch.object(ear, "model") as model:
                model.transcribe.return_value = [MagicMock(text=text, avg_logprob=sure)], None
                self.assertEqual(ear._transcribe(np.ones(9, dtype=np.float32)), heard)

    def test_a_microphone_that_was_unplugged_is_used_again(self):
        ear = make_ear(on_problem=Mock())
        plans = ["works for a moment", "error", "error", "works"]
        opened = []

        def microphone(callback, **options):
            plan = plans[len(opened)]
            opened.append(plan)
            if plan == "error":
                raise speech_to_text.sd.PortAudioError("no device")
            time.sleep(0.02)
            callback(np.zeros((CHUNK_SIZE, 1)), CHUNK_SIZE, None, None)
            return MagicMock()

        with patch.object(speech_to_text, "sd") as sd, patch.object(speech_to_text, "LOST_AFTER_SEC", 0.2):
            sd.PortAudioError, sd.InputStream = OSError, microphone
            run_until(ear, ear._use_microphone, lambda: len(opened) == 4)
            self.assertEqual(ear.on_problem.call_count, 1)
            with self.assertRaises(OSError):  # none at all: the caller says so
                ear.running, plans[0], opened[:] = True, "error", []
                ear._use_microphone()

    def test_one_failure_of_the_voice_detector_does_not_end_listening(self):
        ear, answers = make_ear(), [RuntimeError("busy"), np.array([0.99])]

        def detector(audio):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        ear.vad_model = detector
        for _ in range(2):
            ear.audio_queue.put(np.full((CHUNK_SIZE, 1), 0.5, dtype=np.float32))
        run_until(ear, lambda: ear._keep_running(ear._process_audio_loop), lambda: ear.speech_chunks)
        self.assertTrue(ear.speech_chunks)

    def test_microphone_reopens_after_a_failed_transcription(self):
        ear = make_ear()
        ear.model.transcribe.side_effect = RuntimeError("out of memory")
        self.addCleanup(setattr, ear.model.transcribe, "side_effect", None)
        ear.muted, ear.state = True, ear.STATE_TRANSCRIBING
        ear.transcribe_queue.put(np.ones(16000, dtype=np.float32))
        run_until(ear, ear._transcription_worker, lambda: not ear.muted)
        self.assertFalse(ear.muted)
        self.assertEqual(ear.state, ear.STATE_LISTENING)
