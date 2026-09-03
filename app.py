"""
================================================================================
           PROJECT MARKUS: DESKTOP EXECUTABLE APPLICATION (JARVIS UI)
================================================================================
Copyright (c) 2026 Sarthak. All Rights Reserved.
Licensed under the Sarthak Proprietary & Source-Available License.

Style: Modern Apple Exclusive / Minimalist High-Tech Interface
Visual Components:
  - Small Digital Clock with Seconds + Date (Image 1 Style: 03:09:56 AM | Friday, September 04, 2026)
  - Circular Radial Spectrum Equalizer (Image 2 Style: Neon Cyan Radial Bars radiating outward)
  - Dynamic Scale Animation while Speaking / Listening
  - Embedded HUD Badge displaying live 'LISTENING', 'SPEAKING', and 'STANDBY' states
Target Silicon: NVIDIA GeForce GTX 1650 Ti (Strict 4GB VRAM ceiling)
Framework: PyQt6 (Offline capable, borderless frameless canvas, live backend integration)
================================================================================
"""

import datetime
import json
import math
import os
import re
import sys
import threading
import time
import urllib.request
from typing import Dict, List, Optional

from PyQt6.QtCore import (
    QEasingCurve,
    QObject,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QThread,
    QTimer,
    pyqtProperty,
    pyqtSignal,
    pyqtSlot,
)
from PyQt6.QtGui import (
    QCloseEvent,
    QColor,
    QFont,
    QFontDatabase,
    QIcon,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

# ------------------------------------------------------------------------------
# DIRECTORY & ASSET CONFIGURATION (PYINSTALLER COMPATIBLE)
# ------------------------------------------------------------------------------
if getattr(sys, "frozen", False):
    PROJECT_ROOT = os.path.dirname(sys.executable)
else:
    PROJECT_ROOT = os.path.abspath(os.path.dirname(__file__))

CONFIG_DIR = os.path.join(PROJECT_ROOT, "config")
FONTS_DIR = os.path.join(CONFIG_DIR, "fonts")
MODELS_DIR = os.path.join(PROJECT_ROOT, "models")
DATA_DIR = os.path.join(PROJECT_ROOT, "data")
MEMORY_DIR = os.path.join(PROJECT_ROOT, "jarvis_memory")

PROFILE_FILE = os.path.join(CONFIG_DIR, "user_profile.json")

os.makedirs(CONFIG_DIR, exist_ok=True)
os.makedirs(FONTS_DIR, exist_ok=True)
os.makedirs(MODELS_DIR, exist_ok=True)
os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(MEMORY_DIR, exist_ok=True)

# Required Local Models for Offline JARVIS Pipeline
REQUIRED_MODELS = {
    "qwen2.5-1.5b-instruct-q4_k_m.gguf": {
        "url": "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "size_mb": 1040,
        "alt_paths": [
            os.path.join(MODELS_DIR, "qwen2.5-1.5b-instruct-q4_k_m.gguf"),
            os.path.join(MODELS_DIR, "qwen2.5-1.5b-instruct", "qwen2.5-1.5b-instruct-q4_k_m.gguf"),
        ],
    },
    "indicconformer-120m.onnx": {
        "url": "https://huggingface.co/ai4bharat/indicconformer_stt_en_hybrid_rnnt_large/resolve/main/model.onnx",
        "size_mb": 490,
        "alt_paths": [
            os.path.join(MODELS_DIR, "indicconformer-120m.onnx"),
            os.path.join(MODELS_DIR, "indic-conformer-onnx-sherpa", "model.onnx"),
        ],
    },
    "tokens.txt": {
        "url": "https://huggingface.co/ai4bharat/indicconformer_stt_en_hybrid_rnnt_large/resolve/main/tokens.txt",
        "size_mb": 1,
        "alt_paths": [
            os.path.join(MODELS_DIR, "tokens.txt"),
            os.path.join(MODELS_DIR, "indic-conformer-onnx-sherpa", "tokens.txt"),
        ],
    },
}

# ------------------------------------------------------------------------------
# POPPINS GOOGLE FONT MANAGER
# ------------------------------------------------------------------------------
POPPINS_URLS = {
    "Poppins-Regular.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/Poppins-Regular.ttf",
    "Poppins-Medium.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/Poppins-Medium.ttf",
    "Poppins-SemiBold.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/Poppins-SemiBold.ttf",
    "Poppins-Light.ttf": "https://raw.githubusercontent.com/google/fonts/main/ofl/poppins/Poppins-Light.ttf",
}


def setup_poppins_font() -> str:
    """Verifies if Poppins is installed or registered; downloads if missing."""
    families = QFontDatabase.families()
    if "Poppins" in families:
        return "Poppins"

    loaded = False
    for filename, url in POPPINS_URLS.items():
        local_path = os.path.join(FONTS_DIR, filename)
        if not os.path.exists(local_path):
            try:
                urllib.request.urlretrieve(url, local_path)
            except Exception:
                pass

        if os.path.exists(local_path):
            font_id = QFontDatabase.addApplicationFont(local_path)
            if font_id != -1:
                loaded = True

    families = QFontDatabase.families()
    if "Poppins" in families or loaded:
        return "Poppins"

    return "Segoe UI" if os.name == "nt" else "Helvetica Neue"


# ------------------------------------------------------------------------------
# NATIVE WINDOWS 11 / MODERN CAPTION BUTTONS
# ------------------------------------------------------------------------------
class CaptionType:
    THEME = "THEME"
    MINIMIZE = "MINIMIZE"
    MAXIMIZE = "MAXIMIZE"
    RESTORE = "RESTORE"
    CLOSE = "CLOSE"


class WindowCaptionButton(QPushButton):
    """
    Pixel-perfect native Windows 11 caption button:
      - 0-margin flush corner alignment
      - Crisp 1px vector-rendered geometry (no font artifacts)
      - Native hover and pressed states (including Windows red on close)
    """

    def __init__(self, btn_type: str, parent=None, is_dark_mode: bool = True):
        super().__init__(parent)
        self.btn_type = btn_type
        self.is_dark_mode = is_dark_mode
        self.setFixedSize(46, 32)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setStyleSheet("border: none; margin: 0; padding: 0;")
        self._hovered = False
        self._pressed = False

    def enterEvent(self, event):
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hovered = False
        self._pressed = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = True
            self.update()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed = False
            self.update()
        super().mouseReleaseEvent(event)

    def set_theme(self, is_dark_mode: bool):
        self.is_dark_mode = is_dark_mode
        self.update()

    def set_type(self, btn_type: str):
        self.btn_type = btn_type
        self.update()

    def paintEvent(self, event: QPaintEvent):
        painter = QPainter(self)
        w = self.width()
        h = self.height()
        cx = w // 2
        cy = h // 2

        # 1. Background Fill on Hover / Press
        if self.btn_type == CaptionType.CLOSE:
            if self._pressed:
                painter.fillRect(0, 0, w, h, QColor(196, 43, 28))
            elif self._hovered:
                painter.fillRect(0, 0, w, h, QColor(232, 17, 35))
        else:
            if self._pressed:
                bg = QColor(255, 255, 255, 35) if self.is_dark_mode else QColor(0, 0, 0, 30)
                painter.fillRect(0, 0, w, h, bg)
            elif self._hovered:
                bg = QColor(255, 255, 255, 20) if self.is_dark_mode else QColor(0, 0, 0, 18)
                painter.fillRect(0, 0, w, h, bg)

        # 2. Vector Icon Color
        if self.btn_type == CaptionType.CLOSE and self._hovered:
            icon_color = QColor(255, 255, 255)
        else:
            icon_color = QColor(245, 245, 247) if self.is_dark_mode else QColor(29, 29, 31)

        pen = QPen(icon_color, 1)
        painter.setPen(pen)

        # 3. Vector Rendering
        if self.btn_type == CaptionType.MINIMIZE:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.drawLine(cx - 5, cy, cx + 5, cy)

        elif self.btn_type == CaptionType.MAXIMIZE:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(cx - 5, cy - 5, 9, 9)

        elif self.btn_type == CaptionType.RESTORE:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(cx - 3, cy - 5, 7, 7)
            painter.drawRect(cx - 5, cy - 3, 7, 7)

        elif self.btn_type == CaptionType.CLOSE:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.drawLine(cx - 4, cy - 4, cx + 4, cy + 4)
            painter.drawLine(cx + 4, cy - 4, cx - 4, cy + 4)

        elif self.btn_type == CaptionType.THEME:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            if self.is_dark_mode:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(cx - 3, cy - 3, 6, 6)
                painter.drawLine(cx, cy - 6, cx, cy - 5)
                painter.drawLine(cx, cy + 5, cx, cy + 6)
                painter.drawLine(cx - 6, cy, cx - 5, cy)
                painter.drawLine(cx + 5, cy, cx + 6, cy)
            else:
                painter.setBrush(icon_color)
                path = QPainterPath()
                path.addEllipse(cx - 4, cy - 5, 9, 9)
                sub_path = QPainterPath()
                sub_path.addEllipse(cx - 2, cy - 6, 8, 8)
                crescent = path.subtracted(sub_path)
                painter.fillPath(crescent, icon_color)


# ------------------------------------------------------------------------------
# CIRCULAR RADIAL EQUALIZER & AUDIO SPECTRUM VISUALIZER
# ------------------------------------------------------------------------------
class VisualizerState:
    STANDBY = "STANDBY"
    LISTENING = "LISTENING"
    THINKING = "THINKING"
    SPEAKING = "SPEAKING"


class RadialSpectrumWidget(QWidget):
    """
    Circular Audio Visualizer (Matching User Specification):
      - Perimeter of radial equalizer bars radiating outward in neon cyan.
      - Dynamic scaling animation when speaking (circle expands and contracts).
      - Bars rise, ripple, and peak with frequency harmonics.
      - Center HUD badge displaying active state: 'LISTENING', 'SPEAKING', 'STANDBY'.
    """

    def __init__(self, parent=None, is_dark_mode: bool = True):
        super().__init__(parent)
        self.is_dark_mode = is_dark_mode
        self.state = VisualizerState.STANDBY
        self.setFixedSize(320, 290)

        self.num_bars = 60
        self.phase = 0.0
        self.scale_phase = 0.0
        self.current_scale = 1.0
        self.target_scale = 1.0

        # Bar height smoothing buffers
        self.bar_heights = [4.0] * self.num_bars
        self.target_heights = [4.0] * self.num_bars

        # 60 FPS animation loop
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._animate_frame)
        self.timer.start(16)

    def set_theme(self, is_dark_mode: bool):
        self.is_dark_mode = is_dark_mode
        self.update()

    def set_state(self, new_state: str):
        self.state = new_state
        self.update()

    def _animate_frame(self):
        # 1. Update dynamic scaling based on state
        if self.state == VisualizerState.SPEAKING:
            speed = 0.08
            self.scale_phase += 0.09
            # Dynamic harmonic scale oscillation between 1.0 and 1.14
            self.target_scale = 1.0 + 0.12 * abs(math.sin(self.scale_phase))
        elif self.state == VisualizerState.LISTENING:
            speed = 0.05
            self.scale_phase += 0.04
            self.target_scale = 1.0 + 0.035 * math.sin(self.scale_phase)
        else:  # STANDBY or INITIALIZING
            speed = 0.02
            self.target_scale = 1.0

        self.phase += speed
        self.current_scale += (self.target_scale - self.current_scale) * 0.18

        # 2. Compute target radial bar heights
        for i in range(self.num_bars):
            theta = (i / self.num_bars) * (2.0 * math.pi)

            if self.state == VisualizerState.SPEAKING:
                # Energetic audio spectrum ripples with multi-frequency harmonics
                wave1 = math.sin(4.0 * theta + self.phase * 2.0)
                wave2 = math.cos(7.0 * theta - self.phase * 3.0)
                wave3 = math.sin(11.0 * theta + self.phase * 1.5)
                amp = (abs(wave1 * 0.5 + wave2 * 0.3 + wave3 * 0.2)) ** 1.3
                self.target_heights[i] = 8.0 + amp * 34.0

            elif self.state == VisualizerState.LISTENING:
                # Responsive listening undulation
                wave1 = math.sin(3.0 * theta - self.phase * 2.2)
                wave2 = math.cos(5.0 * theta + self.phase * 1.4)
                amp = abs(wave1 * 0.6 + wave2 * 0.4)
                self.target_heights[i] = 6.0 + amp * 18.0

            else:  # STANDBY
                # Subtle gentle breathing baseline
                wave = math.sin(2.0 * theta + self.phase)
                self.target_heights[i] = 4.0 + abs(wave) * 5.0

            # Smooth organic spring interpolation
            self.bar_heights[i] += (self.target_heights[i] - self.bar_heights[i]) * 0.22

        self.update()

    def paintEvent(self, event: QPaintEvent):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        h = self.height()
        cx = w / 2.0
        cy = h / 2.0

        # Base radius scaled dynamically
        r_base = 65.0
        r_inner = r_base * self.current_scale

        # Color palette definition (Cyan / Mint as shown in reference)
        if self.is_dark_mode:
            cyan_primary = QColor(0, 245, 212)      # Electric Cyan (#00F5D4)
            center_bg = QColor(10, 14, 18, 230)
            center_border = QColor(0, 245, 212, 70)
            text_color = QColor(0, 245, 212)
            muted_text = QColor(134, 134, 139)
        else:
            cyan_primary = QColor(0, 160, 185)      # Deep Metallic Teal
            center_bg = QColor(245, 248, 250, 230)
            center_border = QColor(0, 160, 185, 70)
            text_color = QColor(0, 140, 165)
            muted_text = QColor(110, 110, 115)

        # 1. Radial Equalizer Bars (Shooting outward from circle)
        bar_pen = QPen(cyan_primary, 2.8)
        bar_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(bar_pen)

        for i in range(self.num_bars):
            theta = (i / self.num_bars) * (2.0 * math.pi)
            length = self.bar_heights[i]

            x1 = cx + (r_inner + 3.0) * math.cos(theta)
            y1 = cy + (r_inner + 3.0) * math.sin(theta)
            x2 = cx + (r_inner + 3.0 + length) * math.cos(theta)
            y2 = cy + (r_inner + 3.0 + length) * math.sin(theta)

            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

        # 2. Central Dark Glass Circle & Glowing Border
        painter.setPen(QPen(center_border, 1.6))
        painter.setBrush(center_bg)
        painter.drawEllipse(QPointF(cx, cy), r_inner, r_inner)

        # 3. Inner Subtle Ambient Pulse Glow
        if self.state in (VisualizerState.SPEAKING, VisualizerState.LISTENING):
            glow_grad = QRadialGradient(cx, cy, r_inner)
            glow_grad.setColorAt(0.0, QColor(cyan_primary.red(), cyan_primary.green(), cyan_primary.blue(), 25))
            glow_grad.setColorAt(0.8, QColor(cyan_primary.red(), cyan_primary.green(), cyan_primary.blue(), 8))
            glow_grad.setColorAt(1.0, QColor(cyan_primary.red(), cyan_primary.green(), cyan_primary.blue(), 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(glow_grad)
            painter.drawEllipse(QPointF(cx, cy), r_inner - 2, r_inner - 2)

        # 4. Central HUD Status Indicator Badge ('LISTENING' / 'SPEAKING' / 'STANDBY')
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        font = painter.font()
        font.setBold(True)
        font.setPointSize(9)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.8)
        painter.setFont(font)

        if self.state == VisualizerState.SPEAKING:
            status_text = "SPEAKING"
            glyph = "ılı"
            painter.setPen(cyan_primary)
        elif self.state == VisualizerState.LISTENING:
            status_text = "LISTENING"
            glyph = "●"
            painter.setPen(cyan_primary)
        elif self.state == VisualizerState.THINKING:
            status_text = "THINKING"
            glyph = "◌"
            painter.setPen(cyan_primary)
        else:
            status_text = "STANDBY"
            glyph = "○"
            painter.setPen(muted_text)

        # Draw status glyph centered above, uppercase text below
        glyph_font = QFont(font)
        glyph_font.setPointSize(12)
        painter.setFont(glyph_font)
        painter.drawText(QRectF(cx - 50, cy - 20, 100, 20), Qt.AlignmentFlag.AlignCenter, glyph)

        painter.setFont(font)
        painter.drawText(QRectF(cx - 65, cy + 2, 130, 20), Qt.AlignmentFlag.AlignCenter, status_text)


# ------------------------------------------------------------------------------
# MODEL ASSET DOWNLOAD WORKER (NON-BLOCKING QTHREAD)
# ------------------------------------------------------------------------------
class AssetDownloadWorker(QThread):
    progress = pyqtSignal(int, str)
    finished = pyqtSignal()
    failed = pyqtSignal(str)

    def __init__(self, missing_files: List[str]):
        super().__init__()
        self.missing_files = missing_files

    def run(self):
        total_items = len(self.missing_files)
        for index, filename in enumerate(self.missing_files):
            spec = REQUIRED_MODELS.get(filename)
            if not spec:
                continue

            target_path = os.path.join(MODELS_DIR, filename)
            url = spec["url"]
            self.progress.emit(
                int((index / total_items) * 100),
                f"Acquiring {filename} ({spec['size_mb']} MB)...",
            )

            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Markus-Client/2.0"})
                with urllib.request.urlopen(req, timeout=30.0) as response, open(
                    target_path, "wb"
                ) as out_file:
                    total_bytes = int(response.headers.get("content-length", 0))
                    downloaded = 0
                    chunk_size = 1024 * 512

                    while True:
                        chunk = response.read(chunk_size)
                        if not chunk:
                            break
                        out_file.write(chunk)
                        downloaded += len(chunk)
                        if total_bytes > 0:
                            file_pct = downloaded / total_bytes
                            overall_pct = int(((index + file_pct) / total_items) * 100)
                            self.progress.emit(
                                overall_pct,
                                f"Acquiring {filename} ({int(downloaded / (1024*1024))} / {int(total_bytes / (1024*1024))} MB)...",
                            )

            except Exception as e:
                self.failed.emit(f"Asset initialization error: {e}")
                return

        self.progress.emit(100, "All neural assets verified and online.")
        time.sleep(0.5)
        self.finished.emit()


# ------------------------------------------------------------------------------
# REAL BACKEND AGENT HANDSHAKE WORKER (FULLY WIRED)
# ------------------------------------------------------------------------------
class AgentRuntimeWorker(QThread):
    """
    Dedicated background thread orchestrating MarkusCore:
      - Initializes Voice, Brain (Qwen 1.5B GGUF), Ear (Silero VAD + Whisper), Router
      - Intercepts audio events and emits signals to the PyQt GUI
      - Keeps microphone streaming alive via self.core.start()
    """

    speech_heard = pyqtSignal(str)
    agent_speaking = pyqtSignal(str)
    pipeline_finished = pyqtSignal()
    status_update = pyqtSignal(str)
    core_ready = pyqtSignal()
    state_changed = pyqtSignal(str)

    def __init__(self, username: str):
        super().__init__()
        self.username = username
        self.core = None
        self._running = True

    def run(self):
        self.status_update.emit("INITIALIZING...")
        self.state_changed.emit(VisualizerState.STANDBY)
        try:
            from markus_core import MarkusCore

            # 1. Initialize complete offline pipeline within 4GB budget
            self.core = MarkusCore(creator_name=self.username)

            # 2. Intercept audio callbacks to update UI live
            orig_speech_heard = self.core._on_speech_heard

            def hooked_speech_heard(transcript: str):
                self.state_changed.emit(VisualizerState.THINKING)
                self.speech_heard.emit(transcript)
                orig_speech_heard(transcript)
                self.pipeline_finished.emit()
                self.state_changed.emit(VisualizerState.LISTENING)

            self.core.ear.on_transcript = hooked_speech_heard

            # 3. Intercept Voice Synthesis & Playback (SPEAKING state)
            orig_speak = self.core.voice.speak

            def hooked_speak(text: str):
                self.state_changed.emit(VisualizerState.SPEAKING)
                self.agent_speaking.emit(text)
                orig_speak(text)
                self.state_changed.emit(VisualizerState.LISTENING)

            self.core.voice.speak = hooked_speak

            orig_stream_and_play = self.core.voice.stream_and_play

            def hooked_stream_and_play(token_generator):
                self.state_changed.emit(VisualizerState.SPEAKING)
                orig_stream_and_play(token_generator)
                self.state_changed.emit(VisualizerState.LISTENING)

            self.core.voice.stream_and_play = hooked_stream_and_play

            # 4. Wire Ear Listening State Updates
            def hooked_listening_state(is_listening: bool):
                if is_listening:
                    self.state_changed.emit(VisualizerState.LISTENING)
                else:
                    self.state_changed.emit(VisualizerState.STANDBY)

            self.core.ear.on_listening_state = hooked_listening_state

            self.status_update.emit("ONLINE")
            self.core_ready.emit()
            self.state_changed.emit(VisualizerState.LISTENING)

            # 5. Start audio capture event loop (keeps listening alive!)
            self.core.start()

        except Exception as e:
            self.status_update.emit(f"OFFLINE ({e})")
            self.state_changed.emit(VisualizerState.STANDBY)

    def stop(self):
        self._running = False
        if self.core:
            try:
                self.core.shutdown()
            except Exception:
                pass


# ------------------------------------------------------------------------------
# WINDOW HEADER WITH FLUSH NATIVE CONTROLS
# ------------------------------------------------------------------------------
class WindowHeader(QFrame):
    """
    Clean borderless header:
      - Left  : ◉ Markus.
      - Right : [Theme Toggle] [Minimize] [Maximize] [Close]
                Flush against the top-right corner with 0 margins,
                matching modern native title bars.
    """

    theme_toggled = pyqtSignal()

    def __init__(self, parent: QWidget, is_dark_mode: bool = True):
        super().__init__(parent)
        self.parent_window = parent
        self.is_dark_mode = is_dark_mode
        self.setFixedHeight(32)
        self.setStyleSheet("background-color: transparent; border: none; margin: 0; padding: 0;")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 0, 0, 0)
        layout.setSpacing(0)

        # Left Branding: ◉ Markus.
        self.logo_label = QLabel("◉ Markus.")
        self.logo_label.setStyleSheet("font-size: 14px; font-weight: 600; letter-spacing: -0.2px;")
        layout.addWidget(self.logo_label)

        layout.addStretch()

        # 1. Theme Toggle Button
        self.theme_btn = WindowCaptionButton(CaptionType.THEME, self, is_dark_mode=self.is_dark_mode)
        self.theme_btn.setToolTip("Toggle Theme (Dark / Light)")
        self.theme_btn.clicked.connect(self._on_theme_toggle)
        layout.addWidget(self.theme_btn)

        # 2. Minimize Button
        self.min_btn = WindowCaptionButton(CaptionType.MINIMIZE, self, is_dark_mode=self.is_dark_mode)
        self.min_btn.setToolTip("Minimize")
        self.min_btn.clicked.connect(self.parent_window.showMinimized)
        layout.addWidget(self.min_btn)

        # 3. Maximize / Restore Button
        self.max_btn = WindowCaptionButton(CaptionType.MAXIMIZE, self, is_dark_mode=self.is_dark_mode)
        self.max_btn.setToolTip("Maximize / Restore")
        self.max_btn.clicked.connect(self._toggle_maximize)
        layout.addWidget(self.max_btn)

        # 4. Close Button
        self.close_btn = WindowCaptionButton(CaptionType.CLOSE, self, is_dark_mode=self.is_dark_mode)
        self.close_btn.setToolTip("Close")
        self.close_btn.clicked.connect(self.parent_window.close)
        layout.addWidget(self.close_btn)

        self._apply_theme()

    def _toggle_maximize(self):
        if self.parent_window.isMaximized():
            self.parent_window.showNormal()
            self.max_btn.set_type(CaptionType.MAXIMIZE)
        else:
            self.parent_window.showMaximized()
            self.max_btn.set_type(CaptionType.RESTORE)

    def _on_theme_toggle(self):
        self.is_dark_mode = not self.is_dark_mode
        self._apply_theme()
        self.theme_toggled.emit()

    def set_theme(self, is_dark_mode: bool):
        self.is_dark_mode = is_dark_mode
        self._apply_theme()

    def _apply_theme(self):
        text_color = "#F5F5F7" if self.is_dark_mode else "#1D1D1F"
        self.logo_label.setStyleSheet(f"color: {text_color}; font-size: 14px; font-weight: 600; letter-spacing: -0.2px;")
        self.theme_btn.set_theme(self.is_dark_mode)
        self.min_btn.set_theme(self.is_dark_mode)
        self.max_btn.set_theme(self.is_dark_mode)
        self.close_btn.set_theme(self.is_dark_mode)


# ------------------------------------------------------------------------------
# SCREEN 0: ONBOARDING VIEW ("Identify Yourself")
# ------------------------------------------------------------------------------
class OnboardingView(QWidget):
    user_identified = pyqtSignal(str)

    def __init__(self, font_family: str, is_dark_mode: bool = True):
        super().__init__()
        self.font_family = font_family
        self.is_dark_mode = is_dark_mode

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(60, 40, 60, 40)

        self.tag_label = QLabel("INITIALIZE SYSTEM ACCESS")
        self.tag_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.tag_label)

        layout.addSpacing(18)

        self.prompt_label = QLabel("Identify yourself.")
        self.prompt_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.prompt_label)

        layout.addSpacing(32)

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Enter your name")
        self.name_input.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name_input.setFixedWidth(360)
        self.name_input.returnPressed.connect(self._on_submit)
        layout.addWidget(self.name_input, alignment=Qt.AlignmentFlag.AlignCenter)

        layout.addSpacing(28)

        self.confirm_btn = QPushButton("Authenticate")
        self.confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.confirm_btn.setFixedSize(160, 42)
        self.confirm_btn.clicked.connect(self._on_submit)
        layout.addWidget(self.confirm_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        self.set_theme(self.is_dark_mode)

    def set_theme(self, is_dark_mode: bool):
        self.is_dark_mode = is_dark_mode
        text_color = "#F5F5F7" if self.is_dark_mode else "#1D1D1F"
        muted_color = "#86868B" if self.is_dark_mode else "#6E6E73"
        border_color = "#333336" if self.is_dark_mode else "#D1D1D6"
        btn_bg = "#F5F5F7" if self.is_dark_mode else "#1D1D1F"
        btn_fg = "#000000" if self.is_dark_mode else "#FFFFFF"

        self.tag_label.setStyleSheet(
            f"font-family: '{self.font_family}'; font-size: 11px; font-weight: 600; color: {muted_color}; letter-spacing: 4px;"
        )
        self.prompt_label.setStyleSheet(
            f"font-family: '{self.font_family}'; font-size: 34px; font-weight: 300; color: {text_color}; letter-spacing: -0.5px;"
        )
        self.name_input.setStyleSheet(
            f"""
            QLineEdit {{
                font-family: '{self.font_family}';
                font-size: 18px;
                color: {text_color};
                background-color: transparent;
                border: none;
                border-bottom: 1px solid {border_color};
                padding-bottom: 8px;
            }}
            QLineEdit:focus {{
                border-bottom: 1px solid {text_color};
            }}
        """
        )
        self.confirm_btn.setStyleSheet(
            f"""
            QPushButton {{
                font-family: '{self.font_family}';
                font-size: 13px;
                font-weight: 500;
                color: {btn_fg};
                background-color: {btn_bg};
                border: none;
                border-radius: 21px;
            }}
            QPushButton:hover {{
                background-color: {'#FFFFFF' if self.is_dark_mode else '#000000'};
            }}
        """
        )

    def _on_submit(self):
        username = self.name_input.text().strip()
        if username:
            self.user_identified.emit(username)


# ------------------------------------------------------------------------------
# SCREEN 1: ASSET VERIFICATION & DOWNLOAD VIEW
# ------------------------------------------------------------------------------
class AssetVerificationView(QWidget):
    assets_ready = pyqtSignal()

    def __init__(self, font_family: str, missing_files: List[str], is_dark_mode: bool = True):
        super().__init__()
        self.font_family = font_family
        self.missing_files = missing_files
        self.is_dark_mode = is_dark_mode

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(60, 40, 60, 40)

        self.tag_label = QLabel("ENVIRONMENT CONFIGURATION")
        self.tag_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.tag_label)

        layout.addSpacing(16)

        self.title_label = QLabel("Core systems missing from local environment.")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.title_label)

        layout.addSpacing(10)

        self.desc_label = QLabel(
            "Local neural weights (Qwen-2.5 & IndicConformer) are required for 100% offline edge execution."
        )
        self.desc_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.desc_label)

        layout.addSpacing(36)

        self.download_btn = QPushButton("Initialize All Core Systems")
        self.download_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.download_btn.setFixedSize(260, 46)
        self.download_btn.clicked.connect(self._start_download)
        layout.addWidget(self.download_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        layout.addSpacing(30)

        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedWidth(420)
        self.progress_bar.setFixedHeight(2)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar, alignment=Qt.AlignmentFlag.AlignCenter)

        layout.addSpacing(12)

        self.progress_label = QLabel("Standing by for initialization.")
        self.progress_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.progress_label)

        self.set_theme(self.is_dark_mode)

    def set_theme(self, is_dark_mode: bool):
        self.is_dark_mode = is_dark_mode
        text_color = "#F5F5F7" if self.is_dark_mode else "#1D1D1F"
        muted_color = "#86868B" if self.is_dark_mode else "#6E6E73"
        btn_bg = "#F5F5F7" if self.is_dark_mode else "#1D1D1F"
        btn_fg = "#000000" if self.is_dark_mode else "#FFFFFF"
        bar_bg = "#1D1D1F" if self.is_dark_mode else "#E5E5EA"
        bar_chunk = "#F5F5F7" if self.is_dark_mode else "#1D1D1F"

        self.tag_label.setStyleSheet(
            f"font-family: '{self.font_family}'; font-size: 11px; font-weight: 600; color: {muted_color}; letter-spacing: 4px;"
        )
        self.title_label.setStyleSheet(
            f"font-family: '{self.font_family}'; font-size: 24px; font-weight: 300; color: {text_color}; letter-spacing: -0.5px;"
        )
        self.desc_label.setStyleSheet(
            f"font-family: '{self.font_family}'; font-size: 13px; color: {muted_color};"
        )
        self.download_btn.setStyleSheet(
            f"""
            QPushButton {{
                font-family: '{self.font_family}';
                font-size: 13px;
                font-weight: 600;
                color: {btn_fg};
                background-color: {btn_bg};
                border: none;
                border-radius: 23px;
            }}
            QPushButton:hover {{
                background-color: {'#FFFFFF' if self.is_dark_mode else '#000000'};
            }}
        """
        )
        self.progress_bar.setStyleSheet(
            f"""
            QProgressBar {{
                background-color: {bar_bg};
                border: none;
            }}
            QProgressBar::chunk {{
                background-color: {bar_chunk};
            }}
        """
        )
        self.progress_label.setStyleSheet(
            f"font-family: '{self.font_family}'; font-size: 11px; color: {muted_color};"
        )

    def _start_download(self):
        self.download_btn.setEnabled(False)
        self.worker = AssetDownloadWorker(self.missing_files)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished.connect(self._on_finished)
        self.worker.failed.connect(self._on_failed)
        self.worker.start()

    def _on_progress(self, pct: int, status_text: str):
        self.progress_bar.setValue(pct)
        self.progress_label.setText(f"{status_text} ({pct}%)")

    def _on_finished(self):
        self.progress_label.setText("Systems operational.")
        self.assets_ready.emit()

    def _on_failed(self, err_msg: str):
        self.progress_label.setText(err_msg)
        self.download_btn.setEnabled(True)


# ------------------------------------------------------------------------------
# SCREEN 2: THE IDLE SLATE (MATCHING USER REFERENCE UI)
# ------------------------------------------------------------------------------
class IdleSlateView(QWidget):
    """
    Visual Hierarchy Matching User Reference:
      1. Digital Time with Seconds: '03:09:56 AM' (Small, clean font as requested)
      2. Date below Time: 'Friday, September 04, 2026' (Subtle muted steel blue)
      3. Large Center Greeting: 'Welcome back, [User Name]'
      4. Subtitle: 'How can I assist you today?' (Dynamic speech/transcription updates)
      5. Circular Radial Audio Visualizer with animated scale & 'LISTENING'/'SPEAKING' HUD.
    """

    def __init__(self, font_family: str, username: str, is_dark_mode: bool = True):
        super().__init__()
        self.font_family = font_family
        self.username = username
        self.is_dark_mode = is_dark_mode
        self.is_core_online = False

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setContentsMargins(40, 16, 40, 16)
        layout.setSpacing(0)

        # 1. Elegant Digital Time (Small font with seconds: '03:09:56 AM')
        self.time_label = QLabel()
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.time_label)

        layout.addSpacing(3)

        # 2. Date String below Time ('Friday, September 04, 2026')
        self.date_label = QLabel()
        self.date_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.date_label)

        layout.addSpacing(16)

        # 3. Center Greeting: 'Welcome back, Sarthak'
        self.greeting_label = QLabel(f"Welcome back, {self.username}")
        self.greeting_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.greeting_label)

        layout.addSpacing(8)

        # 4. Subtitle Status: 'How can I assist you today?'
        self.subtitle_label = QLabel("Initializing core systems...")
        self.subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.subtitle_label)

        layout.addSpacing(22)

        # 5. Circular Radial Audio Spectrum Visualizer (Image 2 style)
        self.visualizer = RadialSpectrumWidget(self, is_dark_mode=self.is_dark_mode)
        layout.addWidget(self.visualizer, alignment=Qt.AlignmentFlag.AlignCenter)

        # Live Clock Timer (updates every second)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_clock)
        self.timer.start(1000)
        self._update_clock()

        self.set_theme(self.is_dark_mode)

    def _update_clock(self):
        now = datetime.datetime.now()
        self.time_label.setText(now.strftime("%I:%M:%S %p"))
        self.date_label.setText(now.strftime("%A, %B %d, %Y"))

    def set_core_online(self, online: bool):
        self.is_core_online = online
        if online:
            self.subtitle_label.setText("How can I assist you today?")
            self.visualizer.set_state(VisualizerState.LISTENING)
        else:
            self.subtitle_label.setText("Initializing core systems...")
            self.visualizer.set_state(VisualizerState.STANDBY)

    def on_speech_detected(self, text: str):
        self.subtitle_label.setText(f'You: "{text}"')
        self.visualizer.set_state(VisualizerState.THINKING)

    def on_agent_speaking(self, text: str):
        self.subtitle_label.setText(f'Markus: "{text}"')
        self.visualizer.set_state(VisualizerState.SPEAKING)

    def on_pipeline_finished(self):
        self.subtitle_label.setText("How can I assist you today?")
        self.visualizer.set_state(VisualizerState.LISTENING)

    def set_username(self, name: str):
        self.username = name
        self.greeting_label.setText(f"Welcome back, {self.username}")

    def set_theme(self, is_dark_mode: bool):
        self.is_dark_mode = is_dark_mode
        self.visualizer.set_theme(is_dark_mode)

        text_color = "#F5F5F7" if self.is_dark_mode else "#1D1D1F"
        muted_color = "#86868B" if self.is_dark_mode else "#6E6E73"
        date_color = "#6C8EA8" if self.is_dark_mode else "#4A7090"

        # Small, clean digital clock font
        self.time_label.setStyleSheet(
            f"font-family: '{self.font_family}'; font-size: 26px; font-weight: 300; "
            f"color: {text_color}; letter-spacing: 1.5px;"
        )
        self.date_label.setStyleSheet(
            f"font-family: '{self.font_family}'; font-size: 12px; font-weight: 400; "
            f"color: {date_color}; letter-spacing: 0.5px;"
        )
        self.greeting_label.setStyleSheet(
            f"font-family: '{self.font_family}'; font-size: 34px; font-weight: 300; "
            f"color: {text_color}; letter-spacing: -0.6px;"
        )
        self.subtitle_label.setStyleSheet(
            f"font-family: '{self.font_family}'; font-size: 15px; font-weight: 400; "
            f"color: {muted_color}; letter-spacing: 0.2px;"
        )


# ------------------------------------------------------------------------------
# MAIN APPLICATION CONTROLLER
# ------------------------------------------------------------------------------
class MarkusApp(QWidget):
    """Single-File Standalone PyQt6 Application Controller for Project Markus."""

    def __init__(self):
        super().__init__()
        self.font_family = setup_poppins_font()
        self.is_dark_mode = True

        # Borderless Minimalist Canvas Configuration
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)
        self.resize(1020, 680)
        self._center_on_screen()

        self._drag_pos = QPoint()

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Flush Modern Windows Titlebar Header
        self.header = WindowHeader(self, is_dark_mode=self.is_dark_mode)
        self.header.theme_toggled.connect(self._on_theme_toggled)
        root_layout.addWidget(self.header)

        # Screen State Stack
        self.stack = QStackedWidget(self)
        root_layout.addWidget(self.stack)

        self.username = self._load_profile()
        missing_models = self._check_missing_models()

        if not self.username:
            self.onboarding_view = OnboardingView(self.font_family, is_dark_mode=self.is_dark_mode)
            self.onboarding_view.user_identified.connect(self._on_user_identified)
            self.stack.addWidget(self.onboarding_view)
            self.stack.setCurrentWidget(self.onboarding_view)
        elif missing_models:
            self.asset_view = AssetVerificationView(self.font_family, missing_models, is_dark_mode=self.is_dark_mode)
            self.asset_view.assets_ready.connect(self._on_assets_ready)
            self.stack.addWidget(self.asset_view)
            self.stack.setCurrentWidget(self.asset_view)
        else:
            self._show_idle_slate()

        self._apply_global_theme()

    def _center_on_screen(self):
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = (geo.width() - self.width()) // 2
            y = (geo.height() - self.height()) // 2
            self.move(x, y)

    def _on_theme_toggled(self):
        self.is_dark_mode = self.header.is_dark_mode
        self._apply_global_theme()

    def _apply_global_theme(self):
        bg_color = "#000000" if self.is_dark_mode else "#F5F5F7"
        self.setStyleSheet(f"background-color: {bg_color};")

        if hasattr(self, "idle_view") and self.idle_view:
            self.idle_view.set_theme(self.is_dark_mode)
        if hasattr(self, "onboarding_view") and self.onboarding_view:
            self.onboarding_view.set_theme(self.is_dark_mode)
        if hasattr(self, "asset_view") and self.asset_view:
            self.asset_view.set_theme(self.is_dark_mode)

    def _load_profile(self) -> Optional[str]:
        if os.path.exists(PROFILE_FILE):
            try:
                with open(PROFILE_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    return data.get("username")
            except Exception:
                pass
        return None

    def _save_profile(self, name: str):
        self.username = name
        data = {
            "username": name,
            "created_at": datetime.datetime.now().isoformat(),
            "client": "Markus-Executable-v2.0",
        }
        with open(PROFILE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

        self._seed_rag_identity(name)

    def _seed_rag_identity(self, name: str):
        try:
            import chromadb

            client = chromadb.PersistentClient(path=MEMORY_DIR)
            collection = client.get_or_create_collection("markus_user_profile")
            collection.upsert(
                ids=["primary_user"],
                documents=[
                    f"User {name} is the primary creator, sovereign owner, and commander of Markus."
                ],
                metadatas=[{"role": "creator", "username": name}],
            )
        except Exception:
            pass

    def _check_missing_models(self) -> List[str]:
        missing = []
        for filename, spec in REQUIRED_MODELS.items():
            exists = False
            for path in spec["alt_paths"]:
                if os.path.exists(path) and os.path.getsize(path) > 1000:
                    exists = True
                    break
            if not exists:
                missing.append(filename)
        return missing

    def _on_user_identified(self, username: str):
        self._save_profile(username)
        missing_models = self._check_missing_models()
        if missing_models:
            self.asset_view = AssetVerificationView(self.font_family, missing_models, is_dark_mode=self.is_dark_mode)
            self.asset_view.assets_ready.connect(self._on_assets_ready)
            self.stack.addWidget(self.asset_view)
            self.stack.setCurrentWidget(self.asset_view)
        else:
            self._show_idle_slate()

    def _on_assets_ready(self):
        self._show_idle_slate()

    def _show_idle_slate(self):
        self.idle_view = IdleSlateView(self.font_family, self.username or "Sarthak", is_dark_mode=self.is_dark_mode)
        self.stack.addWidget(self.idle_view)
        self.stack.setCurrentWidget(self.idle_view)
        self._start_agent_worker()

    def _start_agent_worker(self):
        self.agent_worker = AgentRuntimeWorker(self.username or "Sarthak")
        self.agent_worker.core_ready.connect(self._on_core_ready)
        self.agent_worker.state_changed.connect(self.idle_view.visualizer.set_state)
        self.agent_worker.speech_heard.connect(self.idle_view.on_speech_detected)
        self.agent_worker.agent_speaking.connect(self.idle_view.on_agent_speaking)
        self.agent_worker.pipeline_finished.connect(self.idle_view.on_pipeline_finished)
        self.agent_worker.start()

    def _on_core_ready(self):
        if hasattr(self, "idle_view") and self.idle_view:
            self.idle_view.set_core_online(True)

    def closeEvent(self, event: QCloseEvent):
        """Clean shutdown of background agent threads on app exit."""
        if hasattr(self, "agent_worker") and self.agent_worker:
            self.agent_worker.stop()
        event.accept()

    def mousePressEvent(self, event: QMouseEvent):
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() <= 32:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent):
        if event.buttons() == Qt.MouseButton.LeftButton and not self._drag_pos.isNull():
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()


# ------------------------------------------------------------------------------
# APPLICATION ENTRYPOINT
# ------------------------------------------------------------------------------
if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = MarkusApp()
    window.show()
    sys.exit(app.exec())
