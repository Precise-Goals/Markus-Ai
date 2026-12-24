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

import hashlib
import os
import sys
import threading
import time
import traceback
import urllib.request
from contextlib import suppress
from typing import List, Optional

import psutil
from PyQt6.QtCore import QEvent, QFileSystemWatcher, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import settings
from config import ASSETS_DIR, MODELS_DIR
from ui import theme
from ui.fields import not_saved
from ui.notices import Notices
from ui.settings_page import SettingsPage
from ui.talk import TalkPage
from ui.titlebar import TitleBar

# Required Local Models for Offline JARVIS Pipeline (Cryptographically Verified)
REQUIRED_MODELS = {
    "qwen2.5-1.5b-instruct-q4_k_m.gguf": {
        "url": "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "size_bytes": 1117320736,
        "size_mb": 1065,
        "sha256": "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
        "alt_paths": [
            os.path.join(MODELS_DIR, "qwen2.5-1.5b-instruct-q4_k_m.gguf"),
            os.path.join(MODELS_DIR, "qwen2.5-1.5b-instruct", "qwen2.5-1.5b-instruct-q4_k_m.gguf"),
        ],
    },
    "indicconformer-120m.onnx": {
        "url": "https://huggingface.co/meetsync/indic-conformer-onnx-sherpa/resolve/main/model.onnx",
        "size_bytes": 493030217,
        "size_mb": 470,
        "sha256": "de357e31130eeeb20cb73575aa9a90b2394b1182ae16ee225112fbe2e4c4aeee",
        "alt_paths": [
            os.path.join(MODELS_DIR, "indicconformer-120m.onnx"),
            os.path.join(MODELS_DIR, "indic-conformer-onnx-sherpa", "model.onnx"),
        ],
    },
    "tokens.txt": {
        "url": "https://huggingface.co/meetsync/indic-conformer-onnx-sherpa/resolve/main/tokens.txt",
        "size_bytes": 73238,
        "size_mb": 1,
        "sha256": "743aeb755c4489bc734a6705578552b072ffb45055aeeb5db19ae7761a424882",
        "alt_paths": [
            os.path.join(MODELS_DIR, "tokens.txt"),
            os.path.join(MODELS_DIR, "indic-conformer-onnx-sherpa", "tokens.txt"),
        ],
    },
}

# ------------------------------------------------------------------------------
# RESUMABLE MODEL ASSET DOWNLOAD WORKER (WITH PAUSE & RESUME CONTROLS)
# ------------------------------------------------------------------------------
class AssetDownloadWorker(QThread):
    progress = pyqtSignal(int, str)
    finished = pyqtSignal()
    failed = pyqtSignal(str)
    paused = pyqtSignal()
    resumed = pyqtSignal()

    def __init__(self, missing_files: List[str]):
        super().__init__()
        self.missing_files = missing_files
        self._is_paused = False
        self._pause_cond = threading.Condition()
        self._is_cancelled = False

    def pause(self):
        with self._pause_cond:
            self._is_paused = True
            self.paused.emit()

    def resume(self):
        with self._pause_cond:
            self._is_paused = False
            self._pause_cond.notify_all()
            self.resumed.emit()

    def cancel(self):
        with self._pause_cond:
            self._is_cancelled = True
            self._is_paused = False
            self._pause_cond.notify_all()

    def run(self):
        os.makedirs(MODELS_DIR, exist_ok=True)
        # Load Hugging Face access token to eliminate 401 Unauthorized
        hf_token = os.getenv("HF_TOKEN")
        total_items = len(self.missing_files)

        for index, filename in enumerate(self.missing_files):
            if self._is_cancelled:
                self.failed.emit("Download paused and cancelled by user.")
                return

            spec = REQUIRED_MODELS.get(filename)
            if not spec:
                continue

            target_path = os.path.join(MODELS_DIR, filename)
            part_path = target_path + ".part"
            url = spec["url"]

            # Check existing partial bytes for resuming
            downloaded_bytes = 0
            if os.path.exists(part_path):
                downloaded_bytes = os.path.getsize(part_path)

            total_file_bytes = spec["size_bytes"]

            headers = {
                "User-Agent": "Markus-Client/2.0",
            }
            if hf_token:
                headers["Authorization"] = f"Bearer {hf_token}"

            mode = "wb"
            if 0 < downloaded_bytes < total_file_bytes:
                headers["Range"] = f"bytes={downloaded_bytes}-"
                mode = "ab"
            else:
                downloaded_bytes = 0
                mode = "wb"

            self.progress.emit(
                int((index / total_items) * 100),
                f"Connecting to {filename} ({spec['size_mb']} MB)...",
            )

            try:
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, timeout=30.0) as response:
                    status = getattr(response, "status", 200)

                    # If server returns 200 instead of 206, it restarted the stream
                    if status == 200 and mode == "ab":
                        downloaded_bytes = 0
                        mode = "wb"

                    content_length = response.headers.get("content-length")
                    if content_length:
                        if status == 206:
                            total_expected = downloaded_bytes + int(content_length)
                        else:
                            total_expected = int(content_length)
                    else:
                        total_expected = total_file_bytes

                    with open(part_path, mode) as out_file:
                        chunk_size = 1024 * 512

                        while True:
                            # 1. Handle pause / cancellation condition
                            with self._pause_cond:
                                while self._is_paused and not self._is_cancelled:
                                    self._pause_cond.wait(timeout=0.2)

                            if self._is_cancelled:
                                self.failed.emit("Download paused. Partial progress saved.")
                                return

                            chunk = response.read(chunk_size)
                            if not chunk:
                                break

                            out_file.write(chunk)
                            downloaded_bytes += len(chunk)

                            file_pct = downloaded_bytes / total_expected if total_expected > 0 else 0
                            overall_pct = int(((index + file_pct) / total_items) * 100)
                            self.progress.emit(
                                overall_pct,
                                f"Acquiring {filename} ({int(downloaded_bytes / (1024*1024))} / {int(total_expected / (1024*1024))} MB)...",
                            )

                # 2. Cryptographic SHA-256 Verification of Completed Part
                self.progress.emit(
                    int(((index + 1) / total_items) * 100),
                    f"Verifying SHA-256 integrity for {filename}...",
                )
                hasher = hashlib.sha256()
                with open(part_path, "rb") as verify_f:
                    while chunk := verify_f.read(4 * 1024 * 1024):
                        hasher.update(chunk)

                computed_sha = hasher.hexdigest().lower()
                expected_sha = spec["sha256"].lower()

                if computed_sha != expected_sha:
                    try:
                        os.remove(part_path)
                    except Exception:
                        pass
                    self.failed.emit(
                        f"Security Alert: SHA-256 checksum mismatch for {filename}!\n"
                        f"Expected: {expected_sha}\nGot: {computed_sha}\nCorrupted file deleted."
                    )
                    return

                # Atomic rename after 100% SHA-256 match
                if os.path.exists(target_path):
                    try:
                        os.remove(target_path)
                    except Exception:
                        pass
                os.rename(part_path, target_path)

            except Exception as e:
                err_str = str(e)
                if "401" in err_str:
                    err_msg = (
                        f"Authentication Error (401 Unauthorized) downloading {filename}.\n"
                        f"Please ensure HF_TOKEN in .env is valid or check network access."
                    )
                else:
                    err_msg = f"Download error on {filename}: {e}"
                self.failed.emit(err_msg)
                return

        self.progress.emit(100, "All neural assets cryptographically verified and online.")
        time.sleep(0.5)
        self.finished.emit()


class CoreThread(QThread):
    """Runs the conversation beside the window. Its events arrive as a signal, in the window's thread."""

    event = pyqtSignal(str, object)
    failed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.core = None
        self._ready = threading.Event()

    def run(self):
        try:
            from markus_core import MarkusCore  # takes seconds, so not before the window is there

            self.core = MarkusCore(self._report)
            self.core.start()
        except Exception as e:
            self.event.emit("error", f"Markus could not start ({e}). Close this window, then open it again.")
            self.failed.emit()

    def _report(self, kind: str, value):
        if kind == "answer":  # the greeting is the first one
            self._ready.set()
        self.event.emit(kind, value)

    def ask(self, text: str):
        """Answer a typed message beside the window. A second message interrupts the answer to the first."""
        threading.Thread(target=self._ask, args=(text,), daemon=True).start()

    def _ask(self, text: str):
        while not self._ready.wait(0.1) and self.isRunning():
            pass  # an answer before the greeting would start a second engine
        if self.core:
            self.core.respond(text)
        else:
            self.event.emit("error", "Markus is not running. Close this window, then open it again.")

    def stop(self):
        """End everything within two seconds. A model that is still loading does not hold the program up."""
        self.blockSignals(True)
        if self.core:
            ending = threading.Thread(target=self.core.shutdown, daemon=True)
            ending.start()
            ending.join(1.5)
        self.wait(300)
        for process in psutil.Process().children(recursive=True):
            with suppress(psutil.Error):
                if process.name() == "llama-server.exe":  # one that was just starting
                    process.kill()

    def say(self, text: str):
        """Speak something that is not an answer. Returns when it was heard."""
        if not (self.core and self.core.voice):
            raise RuntimeError("The voice is still being prepared. Try again in a moment.")
        with self.core._turn:  # an answer ends first, because it switches the microphone on again
            ear = self.core.ear
            if ear:
                ear.pause()  # or the assistant would answer its own words
            try:
                self.core.voice.speak(text)
            finally:
                if ear:
                    ear.resume()
                else:
                    self.event.emit("state", "STANDBY")

    def hush(self):
        self.core.voice.stop()

    def vault(self):
        """The past conversations. The running conversation has them open, so this waits for it."""
        patience = time.monotonic() + 30
        while self.isRunning() and not (self.core and self.core.memory) and time.monotonic() < patience:
            time.sleep(0.1)
        if self.core and self.core.memory:
            return self.core.memory
        from Core.memory_vault import MarkusMemory

        return MarkusMemory()

    def erase(self):
        self.vault().erase()
        if self.core:
            self.core.brain.turns.clear()

    def wake(self):
        """Listen again after a long silence."""
        if self.core and self.core.ear:
            self.core.ear.resume()
        else:
            self.event.emit("error", "I can't hear you now. You can still type to me.")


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
        self.name_input.setMaxLength(settings.SETTINGS["username"].longest)
        self.name_input.setFixedWidth(360)
        self.name_input.returnPressed.connect(self._on_submit)
        layout.addWidget(self.name_input, alignment=Qt.AlignmentFlag.AlignCenter)

        layout.addSpacing(28)

        self.confirm_btn = QPushButton("Authenticate")
        self.confirm_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.confirm_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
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

        # Action Buttons Container (Download / Pause / Resume / Cancel)
        self.btn_layout = QHBoxLayout()
        self.btn_layout.setSpacing(12)
        self.btn_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.action_btn = QPushButton("Initialize All Core Systems")
        self.action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.action_btn.setFixedSize(240, 44)
        self.action_btn.clicked.connect(self._on_action_clicked)
        self.btn_layout.addWidget(self.action_btn)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cancel_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cancel_btn.setFixedSize(100, 44)
        self.cancel_btn.clicked.connect(self._on_cancel_clicked)
        self.cancel_btn.hide()
        self.btn_layout.addWidget(self.cancel_btn)

        layout.addLayout(self.btn_layout)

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

        self.worker: Optional[AssetDownloadWorker] = None
        self.is_downloading = False
        self.is_paused = False

        self.set_theme(self.is_dark_mode)

    def set_theme(self, is_dark_mode: bool):
        self.is_dark_mode = is_dark_mode
        text_color = "#F5F5F7" if self.is_dark_mode else "#1D1D1F"
        muted_color = "#86868B" if self.is_dark_mode else "#6E6E73"
        btn_bg = "#F5F5F7" if self.is_dark_mode else "#1D1D1F"
        btn_fg = "#000000" if self.is_dark_mode else "#FFFFFF"
        cancel_bg = "#2C2C2E" if self.is_dark_mode else "#E5E5EA"
        cancel_fg = "#F5F5F7" if self.is_dark_mode else "#1D1D1F"
        bar_bg = "#1D1D1F" if self.is_dark_mode else "#E5E5EA"
        bar_chunk = "#00F5D4" if self.is_dark_mode else "#00A896"

        self.tag_label.setStyleSheet(
            f"font-family: '{self.font_family}'; font-size: 11px; font-weight: 600; color: {muted_color}; letter-spacing: 4px;"
        )
        self.title_label.setStyleSheet(
            f"font-family: '{self.font_family}'; font-size: 24px; font-weight: 300; color: {text_color}; letter-spacing: -0.5px;"
        )
        self.desc_label.setStyleSheet(
            f"font-family: '{self.font_family}'; font-size: 13px; color: {muted_color};"
        )
        self.action_btn.setStyleSheet(
            f"""
            QPushButton {{
                font-family: '{self.font_family}';
                font-size: 13px;
                font-weight: 600;
                color: {btn_fg};
                background-color: {btn_bg};
                border: none;
                border-radius: 22px;
            }}
            QPushButton:hover {{
                background-color: {'#FFFFFF' if self.is_dark_mode else '#000000'};
            }}
        """
        )
        self.cancel_btn.setStyleSheet(
            f"""
            QPushButton {{
                font-family: '{self.font_family}';
                font-size: 13px;
                font-weight: 500;
                color: {cancel_fg};
                background-color: {cancel_bg};
                border: none;
                border-radius: 22px;
            }}
            QPushButton:hover {{
                background-color: {'#3A3A3C' if self.is_dark_mode else '#D1D1D6'};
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

    def _on_action_clicked(self):
        if not self.is_downloading:
            # Start fresh or resume existing
            self.is_downloading = True
            self.is_paused = False
            self.action_btn.setText("Pause Download ❚❚")
            self.cancel_btn.show()

            self.worker = AssetDownloadWorker(self.missing_files)
            self.worker.progress.connect(self._on_progress)
            self.worker.finished.connect(self._on_finished)
            self.worker.failed.connect(self._on_failed)
            self.worker.start()

        elif not self.is_paused:
            # Currently downloading -> Pause
            if self.worker:
                self.worker.pause()
            self.is_paused = True
            self.action_btn.setText("Resume Download ▶")
            self.progress_label.setText("Download paused. Partial progress saved. Click Resume to continue.")

        else:
            # Currently paused -> Resume
            if self.worker:
                self.worker.resume()
            self.is_paused = False
            self.action_btn.setText("Pause Download ❚❚")
            self.progress_label.setText("Resuming download stream...")

    def _on_cancel_clicked(self):
        if self.worker:
            self.worker.cancel()
        self.is_downloading = False
        self.is_paused = False
        self.action_btn.setText("Resume Download ▶")
        self.cancel_btn.hide()
        self.progress_label.setText("Download stopped. You can resume at any time.")

    def _on_progress(self, pct: int, status_text: str):
        self.progress_bar.setValue(pct)
        self.progress_label.setText(f"{status_text} ({pct}%)")

    def _on_finished(self):
        self.is_downloading = False
        self.is_paused = False
        self.action_btn.setText("Completed ✓")
        self.action_btn.setEnabled(False)
        self.cancel_btn.hide()
        self.progress_label.setText("All neural assets verified and online.")
        self.assets_ready.emit()

    def _on_failed(self, err_msg: str):
        self.is_downloading = False
        self.is_paused = False
        self.action_btn.setText("Retry Download")
        self.cancel_btn.hide()
        self.progress_label.setText(err_msg)


BORDER = 5  # pixels around the window that change its size when dragged


class MarkusWindow(QWidget):
    """The frame around the pages."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Markus")
        self.setWindowIcon(QIcon(os.path.join(ASSETS_DIR, "logo.png")))
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint
                            | Qt.WindowType.WindowMinMaxButtonsHint)
        self.setMinimumSize(820, 560)
        self.resize(1020, 720)
        self.setMouseTracking(True)

        self.core = CoreThread()
        self.title_bar, self.notices, self.pages = TitleBar(self), Notices(), QStackedWidget()
        self.talk, self.settings_page = TalkPage(), SettingsPage(self.core)
        self.title_bar.settings_clicked.connect(self.toggle_settings)
        self.title_bar.theme_clicked.connect(self.toggle_theme)
        self.settings_page.closed.connect(self.toggle_settings)
        self.settings_page.saved.connect(self.apply)
        self.core.event.connect(self.talk.on_event)
        self.core.event.connect(self._on_event)
        self.core.failed.connect(self.talk.ended)
        self.talk.typed.connect(self.core.ask)
        self.talk.woken.connect(self.core.wake)
        self.talk.face.failed.connect(lambda problem: self.notices.check("face", problem))
        self.core.event.connect(self.settings_page.preview.on_event)
        for page in (self.talk, self.settings_page):
            self.pages.addWidget(page)
        QShortcut(QKeySequence("Ctrl+,"), self, self.toggle_settings)

        inside = QWidget()
        inside.setCursor(Qt.CursorShape.ArrowCursor)
        lines = QVBoxLayout(inside)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(0)
        lines.addWidget(self.title_bar)
        around = QVBoxLayout()
        around.setContentsMargins(24, 8, 24, 0)
        around.addWidget(self.notices)
        lines.addLayout(around)
        lines.addWidget(self.pages, 1)
        frame = QVBoxLayout(self)
        frame.setContentsMargins(BORDER, BORDER, BORDER, BORDER)
        frame.addWidget(inside)

        settings.DATA_ROOT.mkdir(parents=True, exist_ok=True)
        self._watcher = QFileSystemWatcher([str(settings.DATA_ROOT)], self)
        self._changed = QTimer(self, singleShot=True, interval=100, timeout=self._read_settings)
        self._watcher.directoryChanged.connect(self._read_soon)  # the terminal replaces the file
        self._watcher.fileChanged.connect(self._read_soon)  # an editor writes into it
        self._shown = None
        self._read_settings()
        s = self._shown
        self.home = self.talk
        missing = self._check_missing_models()
        if not s["username"]:
            self.home = OnboardingView(self.font().family(), s["theme"] == "dark")
            self.home.user_identified.connect(self._on_user_identified)
            self.pages.addWidget(self.home)
        elif missing:
            self._show_downloads(missing)
        else:
            self.core.start()
        self.pages.setCurrentWidget(self.home)
        self.home.setFocus()

    def apply(self, s: dict):
        """Show these settings everywhere."""
        self._shown = s
        self.setStyleSheet(theme.style_sheet(theme.colors(s)))
        for part in (self.title_bar, self.talk, self.settings_page):
            part.apply(s)
        if s["mode"] == "ring" or not self.talk.face.broken:
            self.notices.check("face", "")

    def _on_event(self, kind: str, value):
        if kind == "error":
            self.notices.report(value)
        elif kind == "bye":
            self.close()
        elif kind == "state" and self.core.core.memory:
            self.notices.check("memory", self.core.core.memory.problem)

    def _read_soon(self, _):
        self._changed.start()

    def _read_settings(self):
        """Take over what the terminal, or the user with an editor, changed."""
        self._watcher.addPath(str(settings.SETTINGS_FILE))  # a replaced file is a new one, which nobody watches yet
        self.notices.check("settings", settings.problem())
        s = settings.load()
        if s != self._shown:
            self.apply(s)

    def _check_missing_models(self) -> List[str]:
        return [name for name, spec in REQUIRED_MODELS.items()
                if not any(os.path.exists(path) and os.path.getsize(path) == spec["size_bytes"]
                           for path in spec["alt_paths"])]

    def _on_user_identified(self, username: str):
        self.apply(settings.update(username=username))
        missing = self._check_missing_models()
        if missing:
            self._show_downloads(missing)
        else:
            self._on_assets_ready()

    def _show_downloads(self, missing: List[str]):
        self.home = AssetVerificationView(self.font().family(), missing, settings.load()["theme"] == "dark")
        self.home.assets_ready.connect(self._on_assets_ready)
        self.pages.addWidget(self.home)
        self.pages.setCurrentWidget(self.home)

    def _on_assets_ready(self):
        self.home = self.talk
        self.pages.setCurrentWidget(self.talk)
        self.core.start()

    def toggle_settings(self):
        opening = self.pages.currentWidget() is not self.settings_page
        self.pages.setCurrentWidget(self.settings_page if opening else self.home)
        (self.settings_page.names if opening else self.pages.currentWidget()).setFocus()

    def toggle_theme(self):
        try:
            self.apply(settings.update(theme="light" if settings.load()["theme"] == "dark" else "dark"))
        except OSError as problem:
            self.notices.report(not_saved(problem))

    # ---- keys and mouse -----------------------------------------------------

    def keyPressEvent(self, event):
        """Only keys that the focused control does not need arrive here."""
        if self.pages.currentWidget() is not self.talk:
            return
        if event.key() == Qt.Key.Key_Escape:
            self.talk.setFocus()  # leaves the text field, so that Space wakes her again
        elif event.key() == Qt.Key.Key_Space:
            if self.talk.resting:
                self.core.wake()
        elif event.text().isprintable() and event.text() and not self.talk.input.isReadOnly():
            self.talk.input.setFocus()  # start typing anywhere
            self.talk.input.insert(event.text())

    def _edges(self, place) -> Qt.Edge:
        edges = Qt.Edge(0)
        if not self.isMaximized():
            for edge, near in ((Qt.Edge.LeftEdge, place.x() < BORDER), (Qt.Edge.TopEdge, place.y() < BORDER),
                               (Qt.Edge.RightEdge, place.x() >= self.width() - BORDER),
                               (Qt.Edge.BottomEdge, place.y() >= self.height() - BORDER)):
                if near:
                    edges |= edge
        return edges

    def mouseMoveEvent(self, event):
        edges = self._edges(event.position())
        sides = bool(edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge))
        ends = bool(edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge))
        falling = edges in (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, Qt.Edge.RightEdge | Qt.Edge.BottomEdge)
        self.setCursor(Qt.CursorShape.SizeFDiagCursor if falling else Qt.CursorShape.SizeBDiagCursor if sides and ends
                       else Qt.CursorShape.SizeHorCursor if sides else Qt.CursorShape.SizeVerCursor if ends
                       else Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event):
        edges = self._edges(event.position())
        if event.button() == Qt.MouseButton.LeftButton and edges:
            self.windowHandle().startSystemResize(edges)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.WindowStateChange:
            border = 0 if self.isMaximized() else BORDER
            self.layout().setContentsMargins(border, border, border, border)
        super().changeEvent(event)

    # ---- closing ------------------------------------------------------------

    def closeEvent(self, event):
        if self.focusWidget():
            self.focusWidget().clearFocus()  # saves what was typed in the settings
        self.hide()
        self.core.stop()
        self.talk.face.portrait.close_avatar()
        event.accept()


def main() -> int:
    from config import adopt_old_data

    adopt_old_data()
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")  # follows the style sheet everywhere
    theme.use_font(app)
    window = MarkusWindow()

    def unexpected(kind, problem, trace):
        """PyQt would end the program without a word."""
        traceback.print_exception(kind, problem, trace)
        window.core.event.emit("error", f"Something went wrong: {problem or kind.__name__}")

    sys.excepthook = unexpected
    window.show()
    code = app.exec()
    if window.core.isRunning() or threading.active_count() > 1:
        os._exit(code)  # Python would wait for a model that is still loading
    return code


if __name__ == "__main__":
    sys.exit(main())
