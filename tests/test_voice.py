import io
import threading
import time
import unittest
import wave
from unittest.mock import patch

import numpy as np

import settings
from speech import voice_layer
from speech.voice_layer import RATE, VOICE_PRESETS, MarkusVoice, loudness, pick_voice, split_sentences_stream


def tone(seconds, volume=0.5):
    return volume * np.sin(np.arange(int(RATE * seconds)) * 0.06)


def wav(samples):
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", ""))
        out.writeframes((samples * 32767).astype("<i2").tobytes())
    return file.getvalue()


class Clock:
    """Time passes only while the player waits, so a busy PC cannot fail a test."""

    now = 100.0

    def perf_counter(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        time.sleep(0)


class Speaker:
    """Plays at the speed of a real one, and starts full of silence like a real one."""

    latency = 0.1

    def __init__(self, clock):
        self.clock, self.free_at, self.played = clock, 0.0, []

    def __enter__(self):
        self.free_at = self.clock.now + self.latency
        return self

    def __exit__(self, *error):
        pass

    @property
    def write_available(self):
        return round(RATE * min(self.latency, self.latency - (self.free_at - self.clock.now)))

    def write(self, samples):
        starts = max(self.free_at, self.clock.now)
        self.played.append((starts, np.array(samples)))
        self.free_at = starts + len(samples) / RATE


class OnlineVoice:
    """Stands in for edge_tts.Communicate."""

    sound = wav(np.concatenate([tone(0.2), np.zeros(RATE // 5)]))

    def __init__(self, text, voice, **options):
        self.text = text
        self.calls.append((text, voice))

    async def stream(self):
        yield {"type": "audio", "data": self.sound}


class VoiceTest(unittest.TestCase):
    def setUp(self):
        self.clock, self.levels = Clock(), []
        self.speaker = Speaker(self.clock)
        self.online = type("Online", (OnlineVoice,), {"calls": []})
        self.replace(voice_layer, "time", self.clock)
        self.replace(voice_layer.sd, "OutputStream", lambda **options: self.speaker)
        self.replace(voice_layer.edge_tts, "Communicate", self.online)
        self.voice = MarkusVoice(on_level=lambda level: self.levels.append((self.clock.now, level)))

    def replace(self, target, name, fake):
        patcher = patch.object(target, name, fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def spoken(self):
        return [text for text, voice in self.online.calls]

    def test_levels_follow_what_the_speaker_plays(self):
        self.online.sound = wav(np.concatenate([tone(0.4), np.zeros(int(RATE * 0.4)), tone(0.4)]))
        self.voice.speak("Hello there, friend.")
        begin = self.speaker.played[0][0]
        for moment, level in self.levels[:-1]:
            at = moment - begin
            self.assertGreater(at, -0.01)
            if at < 0.39 or 0.81 < at < 1.19:
                self.assertGreater(level, 0.8, at)
            elif 0.41 < at < 0.75:
                self.assertEqual(level, 0, at)
        self.assertEqual(self.levels[-1][1], 0)
        self.assertAlmostEqual(len(self.levels) / 1.2, 25, delta=2)

    def test_the_mouth_closes_between_sentences(self):
        def answer():
            yield "This is the first one. "
            for _ in range(2000):  # the second one is late
                if self.levels and self.levels[-1][1] == 0:
                    break
                time.sleep(0.001)
            yield "This is the second one."

        self.online.sound = wav(tone(0.2))
        self.voice.stream_and_play(answer())
        is_open = [level > 0 for moment, level in self.levels]
        changes = [now for before, now in zip([False] + is_open, is_open) if before != now]
        self.assertEqual(changes, [True, False, True, False])

    def test_a_broken_level_callback_does_not_stop_the_voice(self):
        def broken(level):
            raise RuntimeError("the window is gone")

        MarkusVoice(on_level=broken).speak("Hello there, friend.")
        self.assertGreaterEqual(sum(len(samples) for start, samples in self.speaker.played), RATE * 0.2)

    def test_the_next_sentence_is_prepared_early_and_kept_in_order(self):
        second_is_ready, decode = threading.Event(), voice_layer.decode

        async def stream(request):
            if "first" in request.text:
                self.assertTrue(second_is_ready.wait(5))
            yield {"type": "audio", "data": wav(tone(0.2, 0.6 if "first" in request.text else 0.3))}

        def decode_and_tell(source):
            samples = decode(source)
            if samples.max() < 0.4:
                second_is_ready.set()
            return samples

        self.online.stream = stream
        self.replace(voice_layer, "decode", decode_and_tell)
        self.voice.speak("This is the first one. This is the second one.")
        starts_at = self.speaker.played[0][0]
        played = np.concatenate([samples for start, samples in self.speaker.played])
        self.assertGreater(played[:RATE // 5].max(), 0.5)
        self.assertLess(played[RATE // 5:].max(), 0.4)
        ends = [start + len(samples) / RATE for start, samples in self.speaker.played]
        gaps = [self.speaker.played[i + 1][0] - ends[i] for i in range(len(ends) - 1)]
        self.assertAlmostEqual(max(gaps), 0)
        last_loud = max(moment for moment, level in self.levels if level)
        self.assertAlmostEqual(last_loud - starts_at, 0.36, delta=0.015)  # when it is heard, not written

    def test_a_changed_voice_applies_to_the_next_sentence(self):
        self.addCleanup(settings.update, voice="auto")
        for name in ("brian-male", "emma-female"):
            settings.update(voice=name)
            self.voice.speak("Hello there, friend.")
        self.assertEqual([voice for text, voice in self.online.calls],
                         ["en-US-BrianMultilingualNeural", "en-US-EmmaMultilingualNeural"])

    def test_a_speaker_that_disappears_is_an_error(self):
        gives_up = time.monotonic() + 5

        class Gone(Speaker):
            @property
            def write_available(self):
                if time.monotonic() > gives_up:
                    raise AssertionError("the voice still waits for the speaker")
                return 0

            def abort(self):
                self.played.append("aborted")

        self.speaker = Gone(self.clock)
        with self.assertRaises(voice_layer.sd.PortAudioError):
            self.voice.speak("Hello there, friend.")
        self.assertEqual(self.speaker.played, ["aborted"])

    def test_failed_answer_leaves_no_thread(self):
        def broken_answer():
            yield "This part was written. "
            raise RuntimeError("the model stopped")

        before = threading.active_count()
        with self.assertRaisesRegex(RuntimeError, "the model stopped"):
            self.voice.stream_and_play(broken_answer())
        self.assertEqual(threading.active_count(), before)
        self.assertEqual(self.spoken(), ["This part was written."])

    def test_loudness_uses_the_range(self):
        quiet, normal, loud = (loudness(tone(0.04, volume)) for volume in (0.002, 0.1, 0.4))
        self.assertEqual(quiet, 0)
        self.assertTrue(0.3 < normal < 0.6 < loud <= 1, (normal, loud))


class ChoiceTest(unittest.TestCase):
    def voice(self, text="Hello there.", old="", **chosen):
        with patch.object(voice_layer, "DEFAULT_VOICE", old):
            return pick_voice({"voice": "auto", "gender": "female", **chosen}, text)

    def test_the_settings_offer_every_voice(self):
        self.assertEqual(settings.SETTINGS["voice"].choices, ("auto", *VOICE_PRESETS))

    def test_auto_follows_the_gender(self):
        self.assertEqual(self.voice(gender="female"), "en-US-AvaMultilingualNeural")
        self.assertEqual(self.voice(gender="male"), "en-US-BrianMultilingualNeural")
        self.assertEqual(self.voice(gender="neutral"), "en-US-EmmaMultilingualNeural")

    def test_a_chosen_voice_wins(self):
        self.assertEqual(self.voice(voice="andrew-male", old="hi_female"), "en-US-AndrewMultilingualNeural")

    def test_the_old_voice_setting_still_works(self):
        self.assertEqual(self.voice(old="guy_conversational"), "en-US-GuyNeural")
        self.assertEqual(self.voice(old="en-GB-SoniaNeural"), "en-GB-SoniaNeural")

    def test_hindi_keeps_the_gender_of_the_voice(self):
        for chosen, hindi in (
            ({"gender": "female"}, "hi-IN-SwaraNeural"),
            ({"gender": "male"}, "hi-IN-MadhurNeural"),
            ({"gender": "neutral"}, "hi-IN-SwaraNeural"),
            ({"gender": "female", "voice": "andrew-male"}, "hi-IN-MadhurNeural"),
            ({"gender": "male", "old": "neerja_expressive"}, "hi-IN-SwaraNeural"),
            ({"gender": "male", "old": "en-GB-RyanNeural"}, "hi-IN-MadhurNeural"),
        ):
            self.assertEqual(self.voice("Ji, मैं ठीक हूँ।", **chosen), hindi, chosen)

    def test_punjabi_is_not_hindi(self):
        self.assertEqual(self.voice("ਮੈਂ ਠੀਕ ਹਾਂ।"), "en-US-AvaMultilingualNeural")


class SentenceTest(unittest.TestCase):
    def check(self, *sentences):
        text = " ".join(sentences)
        for size in (1, 3, len(text)):  # however the model cuts its answer
            pieces = [text[i:i + size] for i in range(0, len(text), size)]
            self.assertEqual(list(split_sentences_stream(pieces)), list(sentences))

    def test_a_dot_inside_a_word_or_number_is_not_an_end(self):
        self.check("It costs 3.5 euros today.", "Look at www.example.com for more.")
        self.check("I met Dr. Rao at 10:30 a.m. near the gate.", "Bring fruit, e.g. apples and pears.")
        self.check("No, I really don't.", "But I can look it up!")

    def test_hindi(self):
        self.check("मैं ठीक हूँ, धन्यवाद।", "आप कैसे हैं आज?", "यह मेरा काम.")
        self.check("कल मैं डॉ. राव से मिला था।", "टिकट की कीमत रु. 500 है।", "वे मेरे पुराने गुरु.", "अब घर चलते हैं।")

    def test_very_short_sentences_join_the_next(self):
        self.check("Yes. Sure! I can do that.", "Anything else today?")

    def test_the_first_sentence_may_end_at_a_comma(self):
        self.check("The weather is clear today,", "and the train leaves at nine, as usual, from here.")
        self.check("It is lovely to see you again, Asha!")

    def test_a_very_long_sentence_may_end_at_a_comma(self):
        long = "The museum opens at nine, closes at five, and stays open until eight on the days when there is a concert or a play in the hall,"
        self.check("Here is the answer.", long, "although nobody has confirmed that for this week.")

    def test_a_sentence_is_ready_as_soon_as_it_is_complete(self):
        pieces = iter(["The first one is done. T", "he second one is not"])
        self.assertEqual(next(split_sentences_stream(pieces)), "The first one is done.")
        self.assertEqual(next(pieces), "he second one is not")

    def test_nothing_to_say(self):
        for text in ("", "  \n", "...", "\U0001f600 **"):
            self.assertEqual(list(split_sentences_stream([text])), [])
