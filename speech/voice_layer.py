"""Speak an answer sentence by sentence, and report how loud each moment is."""

import asyncio
import io
import os
import queue
import re
import tempfile
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait
from itertools import takewhile

import av
import edge_tts
import numpy as np
import pythoncom
import pyttsx3
import sounddevice as sd

import settings
from config import DEFAULT_VOICE, TTS_PITCH, TTS_RATE, TTS_VOLUME

# What the user can choose: the online voice behind it, and its gender.
VOICE_PRESETS = {
    "ava-female": ("en-US-AvaMultilingualNeural", "female"),
    "emma-female": ("en-US-EmmaMultilingualNeural", "female"),
    "neerja-female-indian": ("en-IN-NeerjaExpressiveNeural", "female"),
    "swara-female-hindi": ("hi-IN-SwaraNeural", "female"),
    "andrew-male": ("en-US-AndrewMultilingualNeural", "male"),
    "brian-male": ("en-US-BrianMultilingualNeural", "male"),
    "guy-male": ("en-US-GuyNeural", "male"),
    "prabhat-male-indian": ("en-IN-PrabhatNeural", "male"),
    "madhur-male-hindi": ("hi-IN-MadhurNeural", "male"),
}
# Emma has the pitch closest to the middle: 168 Hz. Ava has 205, Brian and Andrew about 120.
AUTO_VOICE = {"female": "ava-female", "male": "brian-male", "neutral": "emma-female"}
HINDI_VOICE = {"female": "hi-IN-SwaraNeural", "male": "hi-IN-MadhurNeural", "neutral": "hi-IN-SwaraNeural"}
DEVANAGARI = re.compile("[\u0900-\u0963\u0966-\u097f]")  # not "।", which ends sentences in Punjabi and Bengali too
OLD_NAMES = {  # for TTS_VOICE in an older .env
    "brian_multilingual": "brian-male",
    "guy_conversational": "guy-male",
    "prabhat_indian": "prabhat-male-indian",
    "neerja_expressive": "neerja-female-indian",
    "hi_male": "madhur-male-hindi",
    "hi_female": "swara-female-hindi",
}

RATE = 24000  # samples per second
MOMENT = RATE // 25  # samples behind one reported level
LONG = 120  # characters; the online voice needs 5 to 7 seconds for these
AHEAD = 2  # sentences prepared at once; one alone can take longer to arrive than to play
PATIENCE = 8  # seconds without any sound from the online voice; long sentences needed 7
OFFLINE_FOR = 60  # seconds before the online voice is tried again after a failure
SILENCE = np.empty(0, np.float32)

# A comma counts only when enough text follows it.
ENDS = re.compile(r"""[।॥\n]|[.!?…]+["'”’)\]]*(?=\s)|[,;:](?=\s[^.!?…।॥\n]{12})""")
ABBREVIATION = re.compile(
    r"(?<!['’\w\u0900-\u0963])(?:Mr|Mrs|Ms|Dr|Prof|St|Jr|Sr|Smt|Rs|vs|etc|approx|डॉ|रु|[A-Z](?:\.[A-Z])*)\.\W*$",
    re.I)
WORD = re.compile(r"[^\W_]")


class VoiceError(Exception):
    """Something could not be spoken. The message is a sentence for the user."""


class NoSound(Exception):
    """The answer of a voice was only silence."""


def split_sentences_stream(pieces):
    """Yield each sentence as soon as it is complete. A very short one joins the
    next. The first, and a very long one, may end at a comma, so that the voice
    does not have to wait."""
    waiting, started = "", False
    for piece in pieces:
        waiting += piece
        begin = 0
        for end in ENDS.finditer(waiting):
            part = waiting[begin:end.end()].strip()
            if end[0] in ",;:" and len(part) < (LONG if started else 24):
                continue
            if len(part) < 12 or ABBREVIATION.search(part) or not WORD.search(part):
                continue
            yield part
            begin, started = end.end(), True
        waiting = waiting[begin:]
    if WORD.search(waiting):
        yield waiting.strip()


def pick_voice(s: dict, text: str) -> tuple[str, str]:
    """The online voice for this text, and its gender."""
    name = s["voice"]
    if name == "auto":
        name = OLD_NAMES.get(DEFAULT_VOICE, DEFAULT_VOICE) or AUTO_VOICE[s["gender"]]
    voice, gender = VOICE_PRESETS.get(name, (name, s["gender"]))
    return HINDI_VOICE[gender] if DEVANAGARI.search(text) else voice, gender


def loudness(samples: np.ndarray, full: float = 0.25) -> float:
    """0 in a pause, 1 at the loudest vowels. full is the volume (RMS) that counts as 1."""
    volume = float(np.sqrt(np.mean(np.square(samples))))
    return min(1.0, max(0.0, 1.08 * (volume / full) ** 0.65 - 0.08))


def decode(source) -> np.ndarray:
    """Samples ready to play, without the long silence around them."""
    resampler = av.AudioResampler(format="flt", layout="mono", rate=RATE)
    with av.open(source) as file:
        frames = [*file.decode(audio=0), None]  # None collects what the resampler still holds
        samples = np.concatenate(
            [SILENCE, *(part.to_ndarray().ravel() for frame in frames for part in resampler.resample(frame))])
    loud = np.flatnonzero(np.abs(samples) > 0.01)
    if not len(loud):
        raise NoSound
    return samples[max(0, loud[0] - RATE // 20):loud[-1] + RATE // 4]


async def _download(text: str, voice: str, stopped: threading.Event) -> bytes:
    audio = bytearray()

    async def receive():
        request = edge_tts.Communicate(text, voice, rate=TTS_RATE, pitch=TTS_PITCH, volume=TTS_VOLUME)
        async for part in request.stream():
            if part["type"] == "audio":
                audio.extend(part["data"])

    now = asyncio.get_running_loop().time
    task, size, deadline = asyncio.create_task(receive()), 0, now() + PATIENCE
    while not task.done():
        if len(audio) > size:
            size, deadline = len(audio), now() + PATIENCE
        if stopped.is_set() or now() > deadline:
            task.cancel()  # repeated, because closing a dead connection politely takes seconds
        await asyncio.wait([task], timeout=0.05)
    if task.cancelled():
        raise TimeoutError
    task.result()
    return bytes(audio)


def online_speech(text: str, voice: str, stopped: threading.Event) -> np.ndarray:
    # Not asyncio.run(): without internet it can wait many seconds for a name lookup.
    loop = asyncio.new_event_loop()
    try:
        return decode(io.BytesIO(loop.run_until_complete(_download(text, voice, stopped))))
    finally:
        loop.close()


def why_refused(error: Exception, voice: str) -> str:
    """Why the online voice did not speak although the connection works. Empty when the connection failed."""
    if type(error) is ValueError:  # edge_tts checks what it is asked for before it connects
        return f"The online voice cannot start: {error} Correct the TTS_ lines in the .env file."
    if getattr(error, "close_code", None) == 1007:  # how the service answers an unknown name
        return (f"There is no online voice called {voice}. Choose one with the voice setting, "
                "or correct TTS_VOICE in the .env file.")
    lost = isinstance(error, edge_tts.exceptions.ConnectionClosedBeforeAudio)
    if isinstance(error, (NoSound, edge_tts.exceptions.NoAudioReceived)) and not lost:
        return "The online voice does not know the language of this answer. Another voice may know it."
    return ""


def _save_windows_speech(text: str, gender: str, path: str):
    engine = pyttsx3.Engine()  # init() would share one engine between threads
    language = "hi" if DEVANAGARI.search(text) else "en"
    try:
        voices = [v for v in engine.getProperty("voices") if v.languages[0].startswith(language)]
    except Exception:  # pyttsx3 cannot read the details of some extra voices
        voices = []
    if voices:
        voices.sort(key=lambda v: (v.gender or "").lower() != gender)
        engine.setProperty("voice", voices[0].id)
    elif language == "hi":
        return  # an English voice skips Hindi letters without a word
    engine.setProperty("rate", 170)
    engine.save_to_file(text.replace("<", " "), path)  # Windows would read "<" as a command
    engine.runAndWait()


_one_at_a_time = threading.Lock()


def windows_speech(text: str, gender: str) -> np.ndarray:
    """Speak with a voice installed in Windows. The text stays on this PC."""
    with _one_at_a_time, tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        path = os.path.join(folder, "speech.wav")
        pythoncom.CoInitialize()
        try:
            _save_windows_speech(text, gender, path)
            return decode(path)
        except Exception:
            pass  # explained below; pyttsx3 itself hides most reasons
        finally:
            pythoncom.CoUninitialize()
    if DEVANAGARI.search(text):
        raise VoiceError("Windows has no Hindi voice, so Hindi needs the online voice and an internet connection.")
    raise VoiceError("No voice works right now. Check the internet connection for the online voice, "
                     "or the Speech page in Windows Settings for the offline voice.")


class MarkusVoice:
    """on_level gets 0..1 about 25 times a second, when that moment is heard, and 0.0 at the end."""

    def __init__(self, on_level=lambda level: None):
        self.on_level = on_level
        self._stopped = threading.Event()  # belongs to everything asked for since the last stop()
        self._swap = threading.Lock()
        self._turn = threading.Lock()
        self._online_again = 0.0

    def speak(self, text: str):
        self.stream_and_play([text])

    def stream_and_play(self, pieces):
        """Speak text while it is still being written. Returns when everything was heard.
        Raises VoiceError when something could not be spoken, but takes all the text first.
        After stop() it closes the text after the next piece, so the model can stop writing."""
        stopped = self._stopped
        sentences, player, failure = queue.SimpleQueue(), None, None
        with self._turn, ThreadPoolExecutor(AHEAD + 1, "voice") as pool:
            try:
                try:
                    for sentence in split_sentences_stream(takewhile(lambda _: not stopped.is_set(), pieces)):
                        if stopped.is_set():
                            break
                        sentences.put(sentence)
                        player = player or pool.submit(self._play, sentences, pool, stopped)
                    if stopped.is_set() and hasattr(pieces, "close"):
                        pieces.close()
                except Exception as error:
                    failure = error  # raised below, after what was written has been spoken
                sentences.put(None)
                while player and wait([player], timeout=0.1).not_done:
                    pass  # an endless wait would keep Ctrl+C from working on Windows
            except BaseException:  # Ctrl+C
                self.stop()
                raise
            if failure:
                raise failure
            if player:
                player.result()

    def stop(self):
        """Silence everything asked for so far. Any thread may call this."""
        with self._swap:
            self._stopped.set()
            self._stopped = threading.Event()

    def _prepare(self, sentence: str, problems: list, stopped: threading.Event) -> np.ndarray:
        s = settings.load()  # read again, so that a change applies at once
        voice, gender = pick_voice(s, sentence)
        if s["voice_engine"] == "online" and time.perf_counter() >= self._online_again:
            try:
                return online_speech(sentence, voice, stopped)
            except Exception as error:
                if stopped.is_set():
                    return SILENCE
                reason = why_refused(error, voice)
                if reason:
                    problems.append(VoiceError(reason))
                else:
                    self._online_again = time.perf_counter() + OFFLINE_FOR
        return windows_speech(sentence, gender)

    def _play(self, sentences: queue.SimpleQueue, pool: ThreadPoolExecutor, stopped: threading.Event):
        """Play the sentences in order while the next ones are being prepared."""
        problems = []
        # The first one starts before the speaker opens, because opening takes time.
        coming = deque([pool.submit(self._prepare, sentences.get(), problems, stopped)])
        sound, heard, more = SILENCE, deque(), True
        try:
            with sd.OutputStream(samplerate=RATE, channels=1, dtype="float32") as speaker:
                last_room = time.perf_counter()
                while not stopped.is_set():
                    while more and len(coming) < AHEAD and not sentences.empty():
                        sentence = sentences.get()
                        more = sentence is not None
                        if more:
                            coming.append(pool.submit(self._prepare, sentence, problems, stopped))
                    if not len(sound) and coming and coming[0].done():
                        try:
                            sound = coming.popleft().result()
                        except VoiceError as error:
                            problems.append(error)
                        start = time.perf_counter() + speaker.latency - speaker.write_available / RATE
                        heard.extend((start + i / RATE, loudness(sound[i:i + MOMENT]))
                                     for i in range(0, len(sound), MOMENT))
                        heard.append((start + len(sound) / RATE, 0.0))
                    room = speaker.write_available
                    if room or not len(sound):
                        last_room = time.perf_counter()
                    elif time.perf_counter() - last_room > 2:  # it was unplugged, and would never have room again
                        speaker.abort()
                        raise sd.PortAudioError("The speaker stopped playing.")
                    if len(sound) and room:
                        speaker.write(sound[:room])
                        sound = sound[room:]
                    level = None
                    while heard and heard[0][0] <= time.perf_counter():
                        level = heard.popleft()[1]
                    if level is not None:
                        self._report(level)
                    if not (more or coming or len(sound) or heard):
                        break
                    time.sleep(0.005)
                else:
                    speaker.abort()  # drops what the speaker still holds, about 0.2 seconds
        except sd.PortAudioError as error:
            raise VoiceError("No sound could be played. Connect speakers or headphones, choose them "
                             "in Windows, then start the program again.") from error
        finally:
            self._report(0.0)
        if problems and not stopped.is_set():
            raise problems[0]

    def _report(self, level: float):
        try:
            self.on_level(level)
        except Exception:
            pass  # the picture may fail, the voice goes on
