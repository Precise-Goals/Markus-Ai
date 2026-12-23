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
import sys
import threading
import time
import warnings
import numpy as np

# Suppress verbose logs
warnings.filterwarnings("ignore")
logging.getLogger("faster_whisper").setLevel(logging.ERROR)
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"

from config import (
    DEEP_LISTEN_PAUSE_SEC,
    MIC_RMS_THRESHOLD,
    PRE_ROLL_CHUNKS,
    TURN_PAUSE_SEC,
    VAD_SPEECH_CONT,
    VAD_SPEECH_START,
)
from sysutils import safe_print, tracker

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

# ==============================================================================
# MIC THRESHOLD & SOUND CLEARANCE TUNING
# Adjust these values to calibrate how Markus hears you:
# ==============================================================================
# 1. RMS_ENERGY_THRESHOLD: Noise Gate
#    - Discards background hiss, fan hum, AC noise, and room reverb.
#    - Quiet room / whisper: 0.005 | Normal room: 0.008 | Noisy fan/PC: 0.012 - 0.018
RMS_ENERGY_THRESHOLD = float(os.getenv("MIC_RMS_THRESHOLD", "0.008"))

# 2. SPEECH_START_THRESHOLD: Silero VAD Neural Human Voice Onset Confidence (0.0 to 1.0)
#    - Neural classifier that detects human vocal cords and filters non-human sounds
#      (keyboard clatter, clicks, door knocks, throat clearing, dog barks).
#    - High clearance (strictly human voice only): 0.55 - 0.65 | Default: 0.55
SPEECH_START_THRESHOLD = float(os.getenv("VAD_SPEECH_START", "0.55"))

# 3. SPEECH_CONT_THRESHOLD: Voice Continuity Hysteresis Confidence (0.0 to 1.0)
#    - Keeps recording active through soft trailing syllables or quiet mid-sentence words.
#    - Range: 0.35 - 0.45 | Default: 0.38
SPEECH_CONT_THRESHOLD = float(os.getenv("VAD_SPEECH_CONT", "0.38"))

# 4. Conversational Turn Timers
#    - POST_SPEECH_PAUSE_SEC: Silence duration before concluding your turn (default 750ms).
#    - BLANK_PAUSE_SEC: Duration of continuous silence counted as 1 idle cycle.
#    - MAX_BLANK_PAUSES: Idle cycles before entering low-power sleep (default 3).
POST_SPEECH_PAUSE_SEC = float(os.getenv("TURN_PAUSE_SEC", "0.75"))
BLANK_PAUSE_SEC = 3.0
MAX_BLANK_PAUSES = 3
PRE_ROLL_CHUNKS = 10             # ~320 ms pre-speech buffer to catch the very first syllable
LOST_AFTER_SEC = 2.0             # A working microphone sends about 30 blocks a second
MIN_SPEECH_DURATION_SEC = 0.30   # Minimum duration to filter short impulse clicks

# Initial prompt to anchor Whisper towards English, Hindi, and Hinglish without foreign hallucination
LANGUAGE_PROMPT = (
    "The conversation is in English and Hindi (Hinglish). "
    "Examples: Hello Markus, how are you? "
    "Aap kaise ho? What is the weather today? "
    "Dhanyawad, thank you very much."
)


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
        model_size=MODEL_SIZE,
        device="cuda",
        compute_type="int8_float16",
    ):
        self.on_listening = on_listening or (lambda: print("Listening...", flush=True))
        self.on_heard = on_heard or (lambda text: print(f"Heard text: {text}", flush=True))
        self.on_sleep = on_sleep or (lambda: print("[Sleeping... Press any key to listen]", flush=True))
        self.on_problem = on_problem  # one sentence for the user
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
            tracker.step_pipeline_finished()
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

                # Transcribe with Whisper large-v3-turbo
                # Auto-detect language with Hinglish/English bias prompt
                segments, info = self.model.transcribe(
                    audio_data,
                    beam_size=1,
                    best_of=1,
                    temperature=0.0,
                    condition_on_previous_text=False,
                    initial_prompt=LANGUAGE_PROMPT,
                    without_timestamps=True,
                    vad_filter=False,
                    compression_ratio_threshold=2.4,
                    no_speech_threshold=0.6,
                    log_prob_threshold=-1.0,
                    repetition_penalty=1.15,
                )

                text = " ".join(seg.text.strip() for seg in segments).strip()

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
                    tracker.step_transcription_complete(text)
                    with self.state_lock:
                        self.state = self.STATE_PROCESSING
                    self.on_heard(text)
                else:
                    # Empty or noise hallucination: unlock and resume listening cleanly
                    self.resume_listening()
            except Exception as e:
                safe_print(f"[Could not transcribe that: {e}]")
                self.resume_listening()
            finally:
                self.transcribe_queue.task_done()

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
                continue

            audio_flat = chunk.flatten().astype(np.float32)

            with self.state_lock:
                current_state = self.state
                is_muted = self.muted

            if current_state == self.STATE_SLEEPING or is_muted:
                continue

            # RMS Energy Gate
            rms_energy = float(np.sqrt(np.mean(audio_flat ** 2)))
            has_energy = rms_energy >= RMS_ENERGY_THRESHOLD

            # Silero VAD
            # The detector writes into its input, so it gets its own copy.
            speech_prob = float(self.vad_model(audio_flat.copy())[0])

            is_speech_onset = has_energy and (speech_prob >= SPEECH_START_THRESHOLD)
            is_speech_active = has_energy and (speech_prob >= SPEECH_CONT_THRESHOLD)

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
                                tracker.new_turn()
                                tracker.step_audio_captured(full_speech.tobytes(), speech_duration)
                                self.transcribe_queue.put(full_speech)
                            else:
                                self.state = self.STATE_LISTENING
                                self.on_listening()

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
