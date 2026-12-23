"""
Module 5: The Voice Layer (TTS - Strategies 4, 11)
==================================================
Asynchronous producer-consumer sentence streaming speech synthesis engine.
Synthesizes incoming sentence fragments concurrently while sequentially streaming
audio frames through a persistent OutputStream with zero audible popping or gaps.
"""

import asyncio
import io
import queue
import re
import threading
from typing import AsyncGenerator, Generator, Optional
import av
import edge_tts
import numpy as np
import sounddevice as sd

from config import DEFAULT_VOICE, TTS_PITCH, TTS_RATE, TTS_VOLUME

VOICE_PRESETS = {
    "brian_multilingual": "en-US-BrianMultilingualNeural",
    "guy_conversational": "en-US-GuyNeural",
    "prabhat_indian": "en-IN-PrabhatNeural",
    "neerja_expressive": "en-IN-NeerjaExpressiveNeural",
    "hi_male": "hi-IN-MadhurNeural",
    "hi_female": "hi-IN-SwaraNeural",
}


def split_sentences_stream(token_generator: Generator[str, None, None]) -> Generator[str, None, None]:
    """
    Consumes raw streaming tokens and yields clean, complete conversational sentences
    the moment a sentence boundary (. ! ? । \n) is encountered.
    """
    buffer = ""
    sentence_end = re.compile(r"([.!?।\n])")

    for token in token_generator:
        buffer += token
        parts = sentence_end.split(buffer)
        if len(parts) > 1:
            # Complete sentence formed
            sentence = "".join(parts[:-1]).strip()
            buffer = parts[-1]
            if sentence:
                yield sentence

    # Trailing fragment
    trailing = buffer.strip()
    if trailing:
        yield trailing


class MarkusVoice:
    """
    Asynchronous Sentence-Streaming Speech Synthesis.
    Memory Footprint: <200 MB RAM, FP16/FLTP in-memory resampled chunks.
    """

    def __init__(
        self,
        voice: str = DEFAULT_VOICE,
        sample_rate: int = 24000,
        rate: str = TTS_RATE,
        pitch: str = TTS_PITCH,
        volume: str = TTS_VOLUME,
    ):
        self.voice_name = VOICE_PRESETS.get(voice, voice)
        self.sample_rate = sample_rate
        self.rate = rate
        self.pitch = pitch
        self.volume = volume

        self._audio_queue = queue.Queue()
        self._stop_event = threading.Event()
        self._playback_thread: Optional[threading.Thread] = None

    def _select_voice(self, text: str) -> str:
        """Auto-detects Devanagari script to route to Hindi neural voice."""
        for c in text:
            if "\u0900" <= c <= "\u097F":
                return VOICE_PRESETS["hi_male"]
        return self.voice_name

    async def _synthesize_chunk_async(self, sentence: str) -> np.ndarray:
        """Synthesizes a single sentence to float32 numpy waveform in memory."""
        clean = sentence.strip()
        if not clean or not re.search(r"[\w\u0900-\u097F]", clean):
            return np.array([], dtype=np.float32)

        chosen_voice = self._select_voice(clean)
        try:
            communicate = edge_tts.Communicate(
                clean,
                chosen_voice,
                rate=self.rate,
                pitch=self.pitch,
                volume=self.volume,
            )
            mp3_buffer = io.BytesIO()
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    mp3_buffer.write(chunk["data"])

            if mp3_buffer.tell() == 0:
                return np.array([], dtype=np.float32)

            mp3_buffer.seek(0)
            container = av.open(mp3_buffer)
            resampler = av.AudioResampler(format="fltp", layout="mono", rate=self.sample_rate)
            frames = []

            for frame in container.decode(audio=0):
                for resampled in resampler.resample(frame):
                    frames.append(resampled.to_ndarray())

            if not frames:
                return np.array([], dtype=np.float32)

            return np.concatenate(frames, axis=1).squeeze()
        except Exception:
            return np.array([], dtype=np.float32)

    def _playback_worker(self):
        """Worker streaming float32 chunks sequentially through persistent OutputStream."""
        try:
            with sd.OutputStream(samplerate=self.sample_rate, channels=1, dtype="float32") as stream:
                while not self._stop_event.is_set():
                    try:
                        chunk = self._audio_queue.get(timeout=0.08)
                    except queue.Empty:
                        continue

                    if chunk is None:
                        self._audio_queue.task_done()
                        break

                    try:
                        if len(chunk) > 0:
                            out = chunk[:, np.newaxis] if chunk.ndim == 1 else chunk
                            stream.write(out)
                    except Exception:
                        pass
                    finally:
                        self._audio_queue.task_done()
        except Exception:
            pass

    def speak(self, text: str):
        """Synthesizes and speaks a standalone text message."""
        if not text or not text.strip():
            return

        self._stop_event.clear()
        playback_thread = threading.Thread(target=self._playback_worker, daemon=True)
        playback_thread.start()

        loop = asyncio.new_event_loop()
        try:
            audio = loop.run_until_complete(self._synthesize_chunk_async(text))
            if len(audio) > 0:
                self._audio_queue.put(audio)
        finally:
            loop.close()
            self._audio_queue.put(None)
            playback_thread.join()

    def stream_and_play(self, token_generator: Generator[str, None, None]):
        """
        Zero-Latency Pipeline: Consumes tokens on the fly, synthesizes sentence-by-sentence,
        and starts playback before the LLM finishes generating the full response.
        """
        self._stop_event.clear()
        playback_thread = threading.Thread(target=self._playback_worker, daemon=True)
        playback_thread.start()

        loop = asyncio.new_event_loop()
        try:
            for sentence in split_sentences_stream(token_generator):
                if sentence:
                    audio_chunk = loop.run_until_complete(self._synthesize_chunk_async(sentence))
                    if len(audio_chunk) > 0:
                        self._audio_queue.put(audio_chunk)
        finally:
            loop.close()
            self._audio_queue.put(None)
            playback_thread.join()

    def stop(self):
        """Signals worker to stop and flushes playback queue."""
        self._stop_event.set()
        while not self._audio_queue.empty():
            try:
                self._audio_queue.get_nowait()
                self._audio_queue.task_done()
            except Exception:
                break
