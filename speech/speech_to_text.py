"""
Speech-to-Text (STT) Engine for Markus
======================================
Primary Model: OpenAI Whisper large-v3-turbo (via faster-whisper / CTranslate2)
Precision: int8_float16 (CUDA GPU accelerated on GTX 1650)
VRAM Footprint: ~1.5 GB VRAM
Language Strategy:
  - English by default.
  - Automatic language detection for Hindi and Indian regional languages / Hinglish.
  - Anchored initial prompt eliminates non-target foreign language hallucinations.
Features:
  - Silero VAD energy gating for background noise suppression
  - Conversational 400ms pause turn-taking
  - Auto-sleep after 2-3 blank pauses & instant keyboard wake-up
  - Echo suppression: pause_listening() & resume_listening() during TTS playback
  - Output abstraction: 'Listening...' and 'Heard text: ...'
"""

import collections
import logging
import os
import queue
import re
import sys
import threading
import time
import warnings
import numpy as np

# Suppress verbose logs
warnings.filterwarnings("ignore")
logging.getLogger("faster_whisper").setLevel(logging.ERROR)
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

import settings
from config import (
    DEEP_LISTEN_PAUSE_SEC,
    MIC_RMS_THRESHOLD,
    PRE_ROLL_CHUNKS,
    TURN_PAUSE_SEC,
    VAD_SPEECH_CONT,
    VAD_SPEECH_START,
)
from speech.voice_layer import loudness
from sysutils import safe_print

# ---------------------------------------------------------
# Dynamic CUDA DLL Setup for Windows
# ---------------------------------------------------------
def setup_cuda_dlls():
    """Ensure CUDA cuBLAS & cuDNN DLLs installed in site-packages are discovered."""
    for p in sys.path:
        nvidia_dir = os.path.join(p, "nvidia")
        if os.path.isdir(nvidia_dir):
            for sub in os.listdir(nvidia_dir):
                bin_path = os.path.join(nvidia_dir, sub, "bin")
                if os.path.isdir(bin_path):
                    try:
                        os.add_dll_directory(bin_path)
                    except Exception:
                        pass
                    if bin_path not in os.environ.get("PATH", ""):
                        os.environ["PATH"] = bin_path + os.pathsep + os.environ.get("PATH", "")

setup_cuda_dlls()

from config import PROJECT_ROOT, MODELS_DIR
from Core.downloads import speech_model
os.makedirs(MODELS_DIR, exist_ok=True)
os.environ["HF_HOME"] = MODELS_DIR

# Audio & Whisper imports
import sounddevice as sd
from faster_whisper import WhisperModel
from faster_whisper.vad import get_vad_model

# Keyboard listeners
try:
    from pynput import keyboard
    PYNPUT_AVAILABLE = True
except ImportError:
    PYNPUT_AVAILABLE = False

try:
    import msvcrt
    MSVCRT_AVAILABLE = True
except ImportError:
    MSVCRT_AVAILABLE = False


# ---------------------------------------------------------
# Configuration & Constants (Mic & Sound Clearance Tuning)
# ---------------------------------------------------------
MODEL_SIZE = "large-v3-turbo"
SAMPLE_RATE = 16000
CHUNK_SIZE = 512                 # 32 ms chunk at 16 kHz for Silero VAD

# Microphone sensitivity and pause length live in config.py.
BLANK_PAUSE_SEC = 3.0            # Silence counted as one idle cycle
MAX_BLANK_PAUSES = 3             # Idle cycles before sleeping
LOST_AFTER_SEC = 2.0             # A working microphone sends about 30 blocks a second
MIN_SPEECH_DURATION_SEC = 0.30   # Ignores clicks and other short noises
MIC_FULL_VOLUME = 0.1            # RMS of a loud voice near a laptop, shown as level 1

# Shows Whisper both alphabets. With Hindi in Latin letters here, it translated Hindi into English.
EXAMPLE = "Hello {0}, open Notepad. नमस्ते, आप कैसे हैं? मौसम कैसा है? Battery कितनी है? अलविदा। Bye, {0}."
DOUBTFUL = -0.7  # confidence of a single word: noise measured below -0.78, clear speech above -0.40


class ConversationalSTT:
    """
    High-accuracy multilingual conversational STT pipeline powered by Whisper large-v3-turbo.
    """

    STATE_LISTENING = "LISTENING"
    STATE_SPEAKING = "SPEAKING"
    STATE_TRANSCRIBING = "TRANSCRIBING"
    STATE_PROCESSING = "PROCESSING"
    STATE_SLEEPING = "SLEEPING"

    def __init__(
        self,
        on_listening=None,
        on_heard=None,
        on_sleep=None,
        on_problem=safe_print,
        on_level=lambda level: None,  # 0..1 while the microphone listens
        model_size=MODEL_SIZE,
        device="cuda",
        compute_type="int8_float16",
    ):
        self.on_listening = on_listening or (lambda: print("Listening...", flush=True))
        self.on_heard = on_heard or (lambda text: print(f"Heard text: {text}", flush=True))
        self.on_sleep = on_sleep or (lambda: print("[Sleeping... Press any key to listen]", flush=True))
        self.on_problem = on_problem  # one sentence for the user
        self.on_level = on_level
        self._level = 0.0
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type

        # Initialize Whisper and Silero VAD
        self.model = self._init_whisper()
        self.vad_model = get_vad_model()

        self.state = self.STATE_LISTENING
        self.state_lock = threading.Lock()
        self.running = False
        self.muted = False
        self.deep_listening = False

        self.audio_queue = queue.Queue()
        self.transcribe_queue = queue.Queue()

        self.pre_roll = collections.deque(maxlen=PRE_ROLL_CHUNKS)
        self.speech_chunks = []

        self.post_speech_silence = 0.0
        self.idle_silence_time = 0.0
        self.blank_pause_count = 0

        self.kb_listener = None
        self._input_stream = None
        self._last_block = 0.0

    def _init_whisper(self):
        """Initialize Whisper on GPU using int8_float16 or fallback to CPU."""
        hf_token = os.getenv("HF_TOKEN")
        # With a name instead of a folder, the library downloads the model without telling anyone.
        self.model_size = str(speech_model() or self.model_size)
        try:
            import ctranslate2
            if ctranslate2.get_cuda_device_count() > 0:
                try:
                    model = WhisperModel(
                        self.model_size,
                        device="cuda",
                        compute_type=self.compute_type,
                        download_root=MODELS_DIR,
                        use_auth_token=hf_token,
                    )
                except Exception:
                    model = WhisperModel(
                        self.model_size,
                        device="cuda",
                        compute_type=self.compute_type,
                        use_auth_token=hf_token,
                    )
                # Warmup run to compile execution plan
                _ = list(model.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32), beam_size=1)[0])
                return model
        except Exception:
            pass

        # CPU fallback
        threads = min(6, os.cpu_count() or 4)
        return WhisperModel(
            self.model_size,
            device="cpu",
            compute_type="int8",
            cpu_threads=threads,
            download_root=MODELS_DIR,
            use_auth_token=hf_token,
        )

    def pause_listening(self):
        """Mutes mic input while pipeline is processing and speaking."""
        with self.state_lock:
            self.muted = True
            self.state = self.STATE_PROCESSING

    def resume_listening(self):
        """Resume STT listening only after transcription and TTS playback have completely finished."""
        with self.state_lock:
            while not self.audio_queue.empty():
                try:
                    self.audio_queue.get_nowait()
                except Exception:
                    break
            self.pre_roll.clear()
            self.speech_chunks = []
            self.post_speech_silence = 0.0
            self.idle_silence_time = 0.0
            self.blank_pause_count = 0
            self.muted = False
            self.state = self.STATE_LISTENING
            self.on_listening()

    def set_deep_listening(self, enabled: bool):
        """Enable or disable deep listening / long dictation mode."""
        with self.state_lock:
            self.deep_listening = enabled
            self.idle_silence_time = 0.0
            self.blank_pause_count = 0

    def on_keyboard_interaction(self):
        """Called whenever the user presses any key."""
        with self.state_lock:
            if self.state == self.STATE_SLEEPING:
                self.state = self.STATE_LISTENING
                self.idle_silence_time = 0.0
                self.blank_pause_count = 0
                self.pre_roll.clear()
                self.on_listening()
            else:
                self.idle_silence_time = 0.0
                self.blank_pause_count = 0

    def _start_keyboard_listener(self):
        """Start global keyboard monitoring."""
        if PYNPUT_AVAILABLE:
            def on_press(key):
                self.on_keyboard_interaction()

            self.kb_listener = keyboard.Listener(on_press=on_press)
            self.kb_listener.daemon = True
            self.kb_listener.start()

    def _audio_callback(self, indata, frames, time_info, status):
        """Receives raw microphone blocks."""
        self._last_block = time.monotonic()
        if self.running and not self.muted:
            self.audio_queue.put(indata.copy())

    def _keep_running(self, work):
        """One failure must not leave the assistant deaf until the next start."""
        last = ""
        while self.running:
            try:
                work()
            except Exception as e:
                if str(e) != last:  # a broken part would fail 30 times a second
                    last = str(e)
                    self.on_problem(f"Listening had a problem and goes on: {e}")
                time.sleep(0.2)

    def _transcribe(self, audio: np.ndarray, language="en", multilingual=True) -> str:
        """multilingual still finds the language, but while it transcribes. Without a
        language, Whisper reads the audio twice, and the user waits twice as long."""
        segments, _ = self.model.transcribe(
            audio,
            language=language,
            multilingual=multilingual,
            beam_size=1,
            best_of=1,
            temperature=0.0,
            condition_on_previous_text=False,
            initial_prompt=EXAMPLE.format(settings.load()["ai_name"]),
            without_timestamps=True,
            vad_filter=False,
            compression_ratio_threshold=2.4,
            no_speech_threshold=0.6,
            log_prob_threshold=-1.0,
            repetition_penalty=1.15,
        )
        return " ".join(
            segment.text.strip() for segment in segments
            if " " in segment.text.strip() or segment.avg_logprob > DOUBTFUL
        ).strip()

    def _transcription_worker(self):
        """Dedicated background transcription thread."""
        while self.running:
            try:
                audio_data = self.transcribe_queue.get(timeout=0.1)
            except queue.Empty:
                continue

            try:
                # Peak normalize
                max_amp = np.max(np.abs(audio_data))
                if max_amp > 1e-4:
                    audio_data = (audio_data / max_amp) * 0.92

                text = self._transcribe(audio_data)
                if re.search("[\u0600-\u06ff]", text):  # short Hindi sentences sometimes come out as Urdu
                    text = self._transcribe(audio_data, language="hi", multilingual=False)

                # Clean repetitive looping phrases (e.g. 'the, the, the, the')
                if text:
                    words = text.split()
                    cleaned_words = []
                    prev_w = None
                    repeat_count = 0
                    for w in words:
                        clean_w = w.lower().strip(",.?!\"'")
                        if clean_w == prev_w:
                            repeat_count += 1
                            if repeat_count < 2:
                                cleaned_words.append(w)
                        else:
                            repeat_count = 0
                            cleaned_words.append(w)
                            prev_w = clean_w
                    text = " ".join(cleaned_words).strip()

                if text and len(text) > 1:
                    with self.state_lock:
                        self.state = self.STATE_PROCESSING
                    self.on_heard(text)
                else:
                    # Empty or noise hallucination: unlock and resume listening cleanly
                    self.resume_listening()
            except Exception as e:
                self.on_problem(f"I could not understand that ({e}). Please say it again.")
                self.resume_listening()
            finally:
                self.transcribe_queue.task_done()

    def _report_level(self, level: float):
        """Silence is reported once, when the microphone stops listening."""
        if level or self._level:
            try:
                self.on_level(level)
            except Exception:
                pass  # the picture may fail, the microphone goes on
        self._level = level

    def _process_audio_loop(self):
        """VAD and pause segmentation loop."""
        chunk_sec = CHUNK_SIZE / SAMPLE_RATE

        while self.running:
            if MSVCRT_AVAILABLE and msvcrt.kbhit():
                try:
                    msvcrt.getch()
                except Exception:
                    pass
                self.on_keyboard_interaction()

            try:
                chunk = self.audio_queue.get(timeout=0.05)
            except queue.Empty:
                if self.muted:
                    self._report_level(0.0)
                continue

            audio_flat = chunk.flatten().astype(np.float32)

            with self.state_lock:
                current_state = self.state
                is_muted = self.muted

            if current_state == self.STATE_SLEEPING or is_muted:
                self._report_level(0.0)
                continue

            # RMS Energy Gate
            rms_energy = float(np.sqrt(np.mean(audio_flat ** 2)))
            has_energy = rms_energy >= MIC_RMS_THRESHOLD
            self._report_level(loudness(audio_flat, MIC_FULL_VOLUME) if has_energy else 0.0)

            # Silero VAD
            # The detector writes into its input, so it gets its own copy.
            speech_prob = float(self.vad_model(audio_flat.copy())[0])

            is_speech_onset = has_energy and (speech_prob >= VAD_SPEECH_START)
            is_speech_active = has_energy and (speech_prob >= VAD_SPEECH_CONT)

            with self.state_lock:
                # If currently transcribing or playing back voice, ignore incoming audio chunks completely
                if self.state in (self.STATE_TRANSCRIBING, self.STATE_PROCESSING):
                    continue

                if self.state == self.STATE_LISTENING:
                    self.pre_roll.append(audio_flat)

                    if is_speech_onset:
                        self.state = self.STATE_SPEAKING
                        self.speech_chunks = list(self.pre_roll)
                        self.post_speech_silence = 0.0
                        self.idle_silence_time = 0.0
                        self.blank_pause_count = 0
                    else:
                        if not self.deep_listening:
                            self.idle_silence_time += chunk_sec
                            if self.idle_silence_time >= BLANK_PAUSE_SEC:
                                self.idle_silence_time = 0.0
                                self.blank_pause_count += 1

                                if self.blank_pause_count >= MAX_BLANK_PAUSES:
                                    self.state = self.STATE_SLEEPING
                                    self.pre_roll.clear()
                                    self.on_sleep()

                elif self.state == self.STATE_SPEAKING:
                    self.speech_chunks.append(audio_flat)

                    if is_speech_active:
                        self.post_speech_silence = 0.0
                    else:
                        self.post_speech_silence += chunk_sec

                        pause_limit = DEEP_LISTEN_PAUSE_SEC if self.deep_listening else TURN_PAUSE_SEC
                        if self.post_speech_silence >= pause_limit:
                            trailing_chunks = int(self.post_speech_silence / chunk_sec)
                            keep_padding = 2
                            trim_count = max(0, trailing_chunks - keep_padding)

                            if trim_count > 0 and len(self.speech_chunks) > trim_count:
                                valid_chunks = self.speech_chunks[:-trim_count]
                            else:
                                valid_chunks = self.speech_chunks

                            full_speech = np.concatenate(valid_chunks)
                            speech_duration = len(full_speech) / SAMPLE_RATE

                            self.speech_chunks = []
                            self.pre_roll.clear()
                            self.post_speech_silence = 0.0
                            self.idle_silence_time = 0.0
                            self.blank_pause_count = 0

                            if speech_duration >= MIN_SPEECH_DURATION_SEC:
                                # Lock pipeline into TRANSCRIBING: mic is muted and cannot start another turn!
                                self.state = self.STATE_TRANSCRIBING
                                self.muted = True
                                self.transcribe_queue.put(full_speech)
                            else:
                                self.state = self.STATE_LISTENING
                                self.on_listening()
        self._report_level(0.0)

    def start(self):
        """Starts the speech capture and processing loop."""
        self.running = True
        self._start_keyboard_listener()
        self.on_listening()

        tx_thread = threading.Thread(target=self._keep_running, args=(self._transcription_worker,), daemon=True)
        tx_thread.start()

        processing_thread = threading.Thread(target=self._keep_running, args=(self._process_audio_loop,), daemon=True)
        processing_thread.start()

        try:
            self._use_microphone()
        except (KeyboardInterrupt, SystemExit):
            pass
        finally:
            self.stop()

    def _use_microphone(self):
        """Listen until stop(). A microphone that disappears is used again when it is back."""
        first, reported = True, False
        while self.running:
            opened = self._last_block = time.monotonic()
            try:
                self._input_stream = sd.InputStream(
                    samplerate=SAMPLE_RATE,
                    channels=1,
                    dtype="float32",
                    blocksize=CHUNK_SIZE,
                    callback=self._audio_callback,
                )
                with self._input_stream:
                    while self.running and time.monotonic() - self._last_block < LOST_AFTER_SEC:
                        time.sleep(0.1)
            except sd.PortAudioError:
                if first:
                    raise
            first = False
            if self._last_block > opened:  # it worked for a while
                reported = False
            if self.running:
                if not reported:
                    self.on_problem("The microphone is gone. I will listen again when it is back.")
                    reported = True
                time.sleep(LOST_AFTER_SEC / 2)

    def stop(self):
        """Stops the speech pipeline cleanly without atexit errors."""
        self.running = False
        if self._input_stream:
            try:
                self._input_stream.stop()
                self._input_stream.close()
            except Exception:
                pass
            self._input_stream = None
        if self.kb_listener:
            try:
                self.kb_listener.stop()
            except Exception:
                pass


if __name__ == "__main__":
    pipeline = ConversationalSTT()
    pipeline.start()
