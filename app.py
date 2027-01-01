"""The window of Markus: its frame, its pages and the conversation that runs beside it.

Copyright (c) 2026 Sarthak. All Rights Reserved.
Licensed under the Sarthak Proprietary & Source-Available License.
"""

import ctypes
import os
import sys
import threading
import time
import traceback
from contextlib import suppress

import psutil
from PyQt6.QtCore import QEvent, QFileSystemWatcher, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon, QKeySequence, QShortcut
from PyQt6.QtWidgets import QApplication, QStackedWidget, QVBoxLayout, QWidget

import settings
from config import ASSETS_DIR
from ui import theme
from ui.fields import not_saved
from ui.notices import Notices
from ui.settings_page import SettingsPage
from ui.talk import TalkPage
from ui.titlebar import TitleBar
from ui.welcome import Welcome, needed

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
        self._shown, self._parts, self.home = None, [self.title_bar, self.talk, self.settings_page], self.talk
        if needed():
            self.home = Welcome()
            self.home.saved.connect(self.apply)
            self.home.ready.connect(self._begin)
            self.pages.addWidget(self.home)
            self._parts.append(self.home)
        else:
            self.core.start()
        self._read_settings()
        self.pages.setCurrentWidget(self.home)
        self.home.setFocus()

    def apply(self, s: dict):
        """Show these settings everywhere."""
        self._shown = s
        self.setStyleSheet(theme.style_sheet(theme.colors(s)))
        for part in self._parts:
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

    def _begin(self):
        """Everything is here, so the conversation can start."""
        welcome, self.home = self.home, self.talk
        self._parts.remove(welcome)
        self.pages.removeWidget(welcome)
        welcome.hide()  # not deleted, because a download it started may still report to it
        self.pages.setCurrentWidget(self.talk)
        self.talk.setFocus()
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
        # Python would wait for a model that is still loading, and os._exit() can hang in a graphics driver.
        ctypes.windll.kernel32.TerminateProcess(ctypes.c_void_p(-1), code)
    return code


if __name__ == "__main__":
    sys.exit(main())
