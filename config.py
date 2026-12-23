"""
Markus Master Configuration File
================================
Edit this file to adjust Microphone Sensitivity, Sound Clearance,
and Voice (TTS) Pitch, Speed, Volume, and Voice Actor.

All settings here apply globally across the entire Markus pipeline.
You can also override any value using your .env file.
"""

import json
import os
import shutil
import sys
from pathlib import Path

from dotenv import load_dotenv

import settings
from settings import DATA_ROOT
from sysutils.terminal import safe_print

# Frozen-aware PROJECT_ROOT (PyInstaller standalone executable support)
if getattr(sys, "frozen", False):
    PROJECT_ROOT = os.path.dirname(sys.executable)
else:
    PROJECT_ROOT = os.path.abspath(os.path.dirname(__file__))

# Files that ship with Markus. PyInstaller unpacks them to its own folder.
RESOURCE_DIR = getattr(sys, "_MEIPASS", PROJECT_ROOT)
ASSETS_DIR = os.path.join(RESOURCE_DIR, "assets")
FONTS_DIR = os.path.join(RESOURCE_DIR, "config", "fonts")

def _models_dir() -> str:
    """The user's choice, else models/ beside the program if it is there."""
    beside = os.path.join(PROJECT_ROOT, "models")
    return settings.load()["models_dir"] or (
        beside if os.path.isdir(beside) else os.path.join(DATA_DIR, "models")
    )
DATA_DIR = str(DATA_ROOT)
MODELS_DIR = _models_dir()

# Load environment variables from .env if present
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

# ==============================================================================
# 1. VOICE (TTS) SETTINGS
# ==============================================================================
# Available Voice Presets:
#   - "brian_multilingual" : Microsoft's newest natural, expressive human multilingual voice (Default)
#   - "guy_conversational" : Warm, friendly American male assistant
#   - "prabhat_indian"     : Natural Indian English / Hinglish male
#   - "neerja_expressive"  : Expressive Indian female
#   - "hi_male"            : Pure Hindi Madhur Neural (Devanagari)
#   - "hi_female"          : Pure Hindi Swara Neural (Devanagari)
DEFAULT_VOICE = os.getenv("TTS_VOICE", "brian_multilingual")

# Speech Rate / Speed:
#   - "+0%"  : Natural 1.0x human speaking rhythm (Recommended)
#   - "+10%" : Slightly faster, crisp conversational pace
#   - "-10%" : Slower, deliberate pacing
TTS_RATE = os.getenv("TTS_RATE", "+0%")

# Voice Pitch:
#   - "+0Hz" : Natural pitch contour (Recommended)
#   - "+5Hz" : Slightly higher, brighter pitch
#   - "-5Hz" : Deeper, warmer pitch
TTS_PITCH = os.getenv("TTS_PITCH", "+0Hz")

# Audio Output Volume:
#   - "+0%"  : Default balanced volume
#   - "+15%" : Moderate volume boost
#   - "+30%" : High volume boost
TTS_VOLUME = os.getenv("TTS_VOLUME", "+0%")


# ==============================================================================
# 2. MICROPHONE & SOUND CLEARANCE SETTINGS
# ==============================================================================
# 1. Acoustic Noise Gate (RMS_ENERGY_THRESHOLD):
#    Discards constant background sound (PC fan hum, AC rumble, mic hiss).
#    - Quiet room / headset mic: 0.005
#    - Normal room / laptop mic : 0.008 (Default)
#    - Noisy room / high-gain mic: 0.012 - 0.018
MIC_RMS_THRESHOLD = float(os.getenv("MIC_RMS_THRESHOLD", "0.008"))

# 2. Silero VAD Neural Human Voice Confidence (SPEECH_START_THRESHOLD):
#    Neural network (0.0 to 1.0) that detects human vocal cord patterns.
#    Strictly filters out non-human noises: keyboard clicks, coughing, door thumps, chair creaks.
#    - Default: 0.55
#    - High clearance (human voice only): 0.58 - 0.65
#    - More sensitive onset: 0.48 - 0.52
VAD_SPEECH_START = float(os.getenv("VAD_SPEECH_START", "0.55"))

# 3. Voice Continuity Hysteresis (SPEECH_CONT_THRESHOLD):
#    Confidence needed to keep recording active during soft vowels or quiet consonants.
#    Prevents room hiss or typing from keeping speech open.
VAD_SPEECH_CONT = float(os.getenv("VAD_SPEECH_CONT", "0.38"))

# 4. Conversational Turn Pause (POST_SPEECH_PAUSE_SEC):
#    How long you must pause (in seconds) before Markus concludes your turn and transcribes.
#    - Snappy: 0.60s | Comfortable: 0.70s (Calibrated) | Relaxed: 0.85s
TURN_PAUSE_SEC = float(os.getenv("TURN_PAUSE_SEC", "0.70"))

# 5. Deep Listening Pause ("Listen carefully" mode):
#    Extended pause tolerance (seconds) allowing long multi-sentence explanations without cutoffs.
DEEP_LISTEN_PAUSE_SEC = 1.60

# 6. Pre-Roll Buffer:
#    Buffers ~320ms before voice onset so the very first consonant is never clipped.
PRE_ROLL_CHUNKS = 10


def older_copies() -> list:
    """Conversations that older versions kept beside the program. Erasing the memory leaves them alone."""
    return [path for name in ("chroma_db", "interaction_log.jsonl")
            if (path := Path(PROJECT_ROOT, "data", name)).exists()]


def adopt_old_data(old_root=None):
    """Copy what older versions kept beside the program. The originals stay."""
    if old_root is None:
        if os.getenv("MARKUS_DATA"):
            return  # a folder chosen by hand starts clean
        old_root = PROJECT_ROOT
    try:
        with settings.alone("copy"):  # the window and the terminal may start together
            for name in ("chroma_db", "interaction_log.jsonl"):
                old, new = Path(old_root, "data", name), DATA_ROOT / name
                if not old.exists() or new.exists():
                    continue
                part = DATA_ROOT / f"{name}.copying"
                if old.is_dir():
                    shutil.copytree(old, part, dirs_exist_ok=True)
                else:
                    shutil.copy2(old, part)
                os.replace(part, new)
    except OSError as e:
        safe_print(f"Older conversations could not be copied, so I will try again at the next start: {e}")
    if settings.SETTINGS_FILE.exists():
        return  # a name the user removed must not come back
    try:
        settings.update(username=json.loads(Path(old_root, "config", "user_profile.json").read_text("utf-8"))["username"])
    except (OSError, ValueError, KeyError, TypeError):
        pass  # no old profile; the window asks for a name
