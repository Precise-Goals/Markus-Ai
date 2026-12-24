"""Speak an answer sentence by sentence, and report how loud each moment is."""

import asyncio
import io
import queue
import re
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import av
import edge_tts
import numpy as np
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
SILENCE = np.empty(0, np.float32)

# A comma counts only when enough text follows it.
ENDS = re.compile(r"""[।॥\n]|[.!?…]+["'”’)\]]*(?=\s)|[,;:](?=\s[^.!?…।॥\n]{12})""")
ABBREVIATION = re.compile(
    r"(?<!['’\w\u0900-\u0963])(?:Mr|Mrs|Ms|Dr|Prof|St|Jr|Sr|Smt|Rs|vs|etc|approx|डॉ|रु|[A-Z](?:\.[A-Z])*)\.\W*$",
    re.I)
WORD = re.compile(r"[^\W_]")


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


def pick_voice(s: dict, text: str) -> str:
    """The online voice for this text."""
    name = s["voice"]
    if name == "auto":
        name = OLD_NAMES.get(DEFAULT_VOICE, DEFAULT_VOICE) or AUTO_VOICE[s["gender"]]
    voice, gender = VOICE_PRESETS.get(name, (name, s["gender"]))
    return HINDI_VOICE[gender] if DEVANAGARI.search(text) else voice


def loudness(samples: np.ndarray, full: float = 0.25) -> float:
    """0 in a pause, 1 at the loudest vowels. full is the volume (RMS) that counts as 1."""
    volume = float(np.sqrt(np.mean(np.square(samples))))
    return min(1.0, max(0.0, 1.08 * (volume / full) ** 0.65 - 0.08))


def decode(source) -> np.ndarray:
    """Samples ready to play, without the long silence around them. No sound at all is an error."""
    resampler = av.AudioResampler(format="flt", layout="mono", rate=RATE)
    with av.open(source) as file:
        frames = [*file.decode(audio=0), None]  # None collects what the resampler still holds
        samples = np.concatenate(
            [part.to_ndarray().ravel() for frame in frames for part in resampler.resample(frame)])
    loud = np.flatnonzero(np.abs(samples) > 0.01)
    return samples[max(0, loud[0] - RATE // 20):loud[-1] + RATE // 4]


async def _download(text: str, voice: str) -> bytes:
    audio = bytearray()
    request = edge_tts.Communicate(text, voice, rate=TTS_RATE, pitch=TTS_PITCH, volume=TTS_VOLUME)
    async for part in request.stream():
        if part["type"] == "audio":
            audio += part["data"]
    return bytes(audio)


class MarkusVoice:
    """on_level gets 0..1 about 25 times a second, when that moment is heard, and 0.0 at the end."""

    def __init__(self, on_level=lambda level: None):
        self.on_level = on_level
        self._stop_event = threading.Event()

    def speak(self, text: str):
        self.stream_and_play([text])

    def stream_and_play(self, pieces):
        """Speak text while it is still being written. Returns when everything was heard."""
        self._stop_event.clear()
        sentences, player = queue.SimpleQueue(), None
        with ThreadPoolExecutor(AHEAD + 1, "voice") as pool:
            try:
                for sentence in split_sentences_stream(pieces):
                    sentences.put(sentence)
                    player = player or pool.submit(self._play, sentences, pool)
            finally:
                sentences.put(None)
                if player:
                    player.exception()  # waits; the pool must stay open for the player
            if player:
                player.result()

    def stop(self):
        self._stop_event.set()

    def _prepare(self, sentence: str) -> np.ndarray:
        voice = pick_voice(settings.load(), sentence)  # read again, so that a change applies at once
        try:
            return decode(io.BytesIO(asyncio.run(_download(sentence, voice))))
        except Exception:
            return SILENCE

    def _play(self, sentences: queue.SimpleQueue, pool: ThreadPoolExecutor):
        """Play the sentences in order while the next ones are being prepared."""
        # The first one starts before the speaker opens, because opening takes time.
        coming = deque([pool.submit(self._prepare, sentences.get())])
        sound, heard, more = SILENCE, deque(), True
        try:
            with sd.OutputStream(samplerate=RATE, channels=1, dtype="float32") as speaker:
                last_room = time.perf_counter()
                while not self._stop_event.is_set():
                    while more and len(coming) < AHEAD and not sentences.empty():
                        sentence = sentences.get()
                        more = sentence is not None
                        if more:
                            coming.append(pool.submit(self._prepare, sentence))
                    if not len(sound) and coming and coming[0].done():
                        sound = coming.popleft().result()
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
        finally:
            self._report(0.0)

    def _report(self, level: float):
        try:
            self.on_level(level)
        except Exception:
            pass  # the picture may fail, the voice goes on
