import asyncio
import io
import threading
import time
import unittest
import wave
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import settings
from speech import voice_layer
from speech.voice_layer import (
    RATE, VOICE_PRESETS, MarkusVoice, VoiceError, loudness, pick_voice, split_sentences_stream)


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
        self.clock, self.free_at, self.played, self.aborted = clock, 0.0, [], []

    def __enter__(self):
        self.free_at = self.clock.now + self.latency
        return self

    def __exit__(self, *error):
        pass

    def abort(self):
        self.aborted.append(self.clock.now)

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


class WindowsVoice:
    """Stands in for pyttsx3.Engine."""

    voices = [SimpleNamespace(id="david", gender="Male", languages=["en-US"]),
              SimpleNamespace(id="zira", gender="Female", languages=["en-US"])]

    def __init__(self):
        self.chosen, self.job = {}, None

    def getProperty(self, name):
        return self.voices

    def setProperty(self, name, value):
        self.chosen[name] = value

    def save_to_file(self, text, path):
        self.job = text, path

    def runAndWait(self):
        text, path = self.job
        self.calls.append((text, self.chosen.get("voice"), threading.get_ident()))
        with open(path, "wb") as file:
            file.write(OnlineVoice.sound)


class VoiceTest(unittest.TestCase):
    def setUp(self):
        self.clock, self.levels = Clock(), []
        self.speaker = Speaker(self.clock)
        self.online = type("Online", (OnlineVoice,), {"calls": []})
        self.replace(voice_layer, "time", self.clock)
        self.replace(voice_layer.sd, "OutputStream", lambda **options: self.speaker)
        self.replace(voice_layer.edge_tts, "Communicate", self.online)
        self.windows = type("Windows", (WindowsVoice,), {"calls": []})
        self.replace(voice_layer.pyttsx3, "Engine", self.windows)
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
        with self.assertRaisesRegex(VoiceError, "speakers or headphones"):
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

    def lose_internet(self, error=OSError("no internet")):
        async def stream(request):
            raise error
            yield

        self.online.stream = stream

    def test_without_internet_a_windows_voice_of_the_same_gender_speaks(self):
        self.addCleanup(settings.update, gender="female")
        self.lose_internet()
        for gender in ("female", "male"):
            settings.update(gender=gender)
            self.voice.speak("Is 3 < 5 <audio src='x'/> true?")
        self.assertEqual([(text, voice) for text, voice, thread in self.windows.calls],
                         [("Is 3   5  audio src='x'/> true?", "zira"), ("Is 3   5  audio src='x'/> true?", "david")])
        self.assertGreater(max(level for moment, level in self.levels), 0.8)

    def test_the_online_voice_gets_a_pause_after_a_failure(self):
        working = self.online.stream
        self.lose_internet()
        self.voice.speak("This is the first one.")
        self.online.stream = working
        self.voice.speak("This is the second one.")
        self.assertEqual(self.spoken(), ["This is the first one."])
        self.clock.now += voice_layer.OFFLINE_FOR
        self.voice.speak("This is the third one.")
        self.assertEqual(self.spoken(), ["This is the first one.", "This is the third one."])
        self.assertEqual(len(self.windows.calls), 2)

    def test_an_online_voice_that_never_answers_is_given_up(self):
        async def stream(request):
            await asyncio.sleep(60)
            yield

        self.online.stream = stream
        self.replace(voice_layer, "PATIENCE", 0.05)
        self.voice.speak("Hello there, friend.")
        self.assertEqual(len(self.windows.calls), 1)

    def test_text_the_online_voice_cannot_read_is_not_lost_internet(self):
        unread, working = voice_layer.edge_tts.exceptions.NoAudioReceived, self.online.stream

        async def only_silence(request):
            yield {"type": "audio", "data": wav(np.zeros(RATE))}

        for answer in (lambda: self.lose_internet(unread()), lambda: setattr(self.online, "stream", only_silence)):
            answer()
            self.windows.calls.clear()
            with self.assertRaisesRegex(VoiceError, "does not know the language"):
                self.voice.speak("ਮੈਂ ਠੀਕ ਹਾਂ, ਧੰਨਵਾਦ।")
            self.assertEqual(len(self.windows.calls), 1)
            self.online.stream = working
            self.voice.speak("The online voice goes on.")
            self.assertEqual(len(self.windows.calls), 1)

    def test_the_real_reason_is_told_when_no_voice_can_read_it(self):
        self.lose_internet(voice_layer.edge_tts.exceptions.NoAudioReceived())
        self.windows.runAndWait = lambda engine: None
        with self.assertRaisesRegex(VoiceError, "does not know the language"):
            self.voice.speak("ਮੈਂ ਠੀਕ ਹਾਂ, ਧੰਨਵਾਦ।")

    def test_a_wrong_voice_name_is_not_lost_internet(self):
        unknown = voice_layer.edge_tts.exceptions.ConnectionClosedBeforeAudio()
        unknown.close_code = 1007
        for error, reason in ((unknown, "no online voice called en-US-NopeNeural"),
                              (ValueError("Invalid voice 'en-US-NopeNeural'."), "Invalid voice 'en-US-NopeNeural'")):
            self.lose_internet(error)
            with patch.object(voice_layer, "DEFAULT_VOICE", "en-US-NopeNeural"):
                with self.assertRaisesRegex(VoiceError, reason + ".*env"):
                    self.voice.speak("Hello there, friend.")
        self.assertEqual((len(self.spoken()), len(self.windows.calls)), (2, 2))

    def test_a_connection_that_closes_early_is_lost_internet(self):
        self.lose_internet(voice_layer.edge_tts.exceptions.ConnectionClosedBeforeAudio())
        self.voice.speak("This is the first one.")
        self.voice.speak("This is the second one.")
        self.assertEqual((len(self.spoken()), len(self.windows.calls)), (1, 2))

    def test_when_no_voice_works_the_whole_answer_is_still_written(self):
        self.lose_internet()
        self.windows.runAndWait = lambda engine: None  # pyttsx3 hides errors: there is just no file
        written, pieces = [], ["This is the first one. ", "This is the second one. ", "And the end."]
        before = threading.active_count()
        with self.assertRaisesRegex(VoiceError, "No voice works right now"):
            self.voice.stream_and_play(written.append(piece) or piece for piece in pieces)
        self.assertEqual(written, pieces)
        self.assertEqual(threading.active_count(), before)

    def test_offline_sends_nothing_to_the_internet(self):
        self.addCleanup(settings.update, voice="auto", voice_engine="online")
        settings.update(voice="brian-male", voice_engine="offline")
        self.voice.speak("This is the first one. This is the second one.")
        self.windows.runAndWait = lambda engine: None
        with self.assertRaises(VoiceError):
            self.voice.speak("Not even when the Windows voice fails.")
        self.assertEqual(self.spoken(), [])
        self.assertEqual([voice for text, voice, thread in self.windows.calls], ["david", "david"])

    def test_the_setting_says_who_gets_the_text(self):
        self.assertIn("sends every spoken sentence to Microsoft", settings.SETTINGS["voice_engine"].help)

    def test_hindi_is_never_skipped_in_silence(self):
        self.lose_internet()
        with self.assertRaisesRegex(VoiceError, "no Hindi voice"):
            self.voice.speak("मैं ठीक हूँ, धन्यवाद। This part is in English.")
        self.assertEqual([text for text, *rest in self.windows.calls], ["This part is in English."])

    def test_without_a_speaker_the_whole_answer_is_still_written(self):
        def no_speaker(**options):
            raise voice_layer.sd.PortAudioError("no device")

        self.replace(voice_layer.sd, "OutputStream", no_speaker)
        written, pieces = [], ["This is the first one. ", "This is the second one."]
        with self.assertRaisesRegex(VoiceError, "speakers or headphones"):
            self.voice.stream_and_play(written.append(piece) or piece for piece in pieces)
        self.assertEqual(written, pieces)

    def test_stop_silences_at_once_and_the_next_answer_speaks(self):
        asked = []

        def stop_at_the_first_sound(level):
            self.levels.append((self.clock.now, level))
            if level and not asked:
                asked.append(self.clock.now)
                self.voice.stop()

        self.online.sound = wav(tone(5))
        self.voice.on_level = stop_at_the_first_sound
        before = threading.active_count()
        self.voice.speak("This is the first one. This is the second one.")
        self.assertLess(self.speaker.aborted[0] - asked[0], 0.01)
        self.assertEqual(self.levels[-1][1], 0, "the mouth closes")
        self.assertLess(sum(len(samples) for start, samples in self.speaker.played), RATE)
        self.assertEqual(threading.active_count(), before)
        self.voice.speak("This is a new answer.")
        self.assertEqual(self.spoken()[-1], "This is a new answer.")
        self.assertEqual(len(self.speaker.aborted), 1)

    def test_stop_while_the_voice_is_still_being_made(self):
        finished = []

        async def stream(request):
            self.voice.stop()
            await asyncio.sleep(2)
            finished.append(request.text)
            yield

        working, self.online.stream = self.online.stream, stream
        self.voice.speak("Hello there, friend.")
        self.assertEqual((finished, self.speaker.played, self.windows.calls), ([], [], []))
        self.online.stream = working
        self.voice.speak("The online voice is still used.")
        self.assertEqual(self.windows.calls, [])

    def test_stop_ends_the_text_too(self):
        written = []

        def answer():
            try:
                for number in range(100):
                    if number == 3:
                        self.voice.stop()
                    written.append(number)
                    yield f"word {number} and "
            finally:
                written.append("closed")

        text = answer()
        self.voice.stream_and_play(text)
        self.assertEqual(written, [0, 1, 2, 3, "closed"])

    def test_stop_also_ends_an_answer_that_waits_for_its_turn(self):
        waiting = threading.Thread(target=self.voice.speak, args=("This one waits.",))
        arrivals, turn = threading.Semaphore(0), self.voice._turn

        class Turn:
            def __enter__(self):
                arrivals.release()
                turn.acquire()

            def __exit__(self, *error):
                turn.release()

        def stop(level):
            if level and not waiting.ident:
                arrivals.acquire()  # the first one
                waiting.start()
                self.assertTrue(arrivals.acquire(timeout=5))
                self.voice.stop()

        self.voice._turn = Turn()
        self.voice.on_level = stop
        self.voice.speak("This is the first one.")
        waiting.join(5)
        self.assertEqual(self.spoken(), ["This is the first one."])

    def test_ctrl_c_stops_the_voice(self):
        self.online.sound = wav(tone(5))

        def interrupted():
            yield "This is the first one. And"
            while not self.speaker.played:
                time.sleep(0.01)
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.voice.stream_and_play(interrupted())
        self.assertEqual(len(self.speaker.aborted), 1)

    def test_loudness_uses_the_range(self):
        quiet, normal, loud = (loudness(tone(0.04, volume)) for volume in (0.002, 0.1, 0.4))
        self.assertEqual(quiet, 0)
        self.assertTrue(0.3 < normal < 0.6 < loud <= 1, (normal, loud))


class ChoiceTest(unittest.TestCase):
    def voice(self, text="Hello there.", old="", **chosen):
        with patch.object(voice_layer, "DEFAULT_VOICE", old):
            return pick_voice({"voice": "auto", "gender": "female", **chosen}, text)[0]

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
