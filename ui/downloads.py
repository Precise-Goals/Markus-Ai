"""Shows what is missing and downloads it."""

import threading
import time
from collections import Counter
from typing import Callable, NamedTuple

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QVBoxLayout, QWidget

from ui import theme
from ui.fields import Note
from ui.job import Job


class Part(NamedTuple):
    title: str
    size: int
    fetch: Callable  # takes on_progress and cancelled, and continues an unfinished download


def amount(size: int) -> str:
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{max(size / 1e6, 1):.0f} MB"


class DownloadPanel(QWidget):
    """One button that downloads, pauses and continues."""

    finished = pyqtSignal()
    _progress = pyqtSignal(str, object, object)  # sizes above 2 GB do not fit in Qt's int

    def __init__(self, find_parts: Callable[[], list[Part]], verb: str = "Download"):
        super().__init__()
        self._verb = verb
        self._find_parts, self._parts = find_parts, []
        self._stop, self._running = threading.Event(), False
        self.what = QLabel(wordWrap=True)
        self.button = theme.button("", self._click, "main")
        self.bar = QProgressBar(textVisible=False, maximum=1000)
        self.bar.setAccessibleName("Download progress")
        self.bar.hide()
        self.note = Note()
        self._progress.connect(self._show_progress)
        lines = QVBoxLayout(self)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(12)
        lines.addWidget(self.what)
        self.buttons = QHBoxLayout()
        self.buttons.setSpacing(8)
        self.buttons.addWidget(self.button)
        self.buttons.addStretch()
        lines.addLayout(self.buttons)
        lines.addWidget(self.bar)
        lines.addWidget(self.note)
        self.refresh()

    def refresh(self):
        """Look again at what is missing."""
        if self._running:
            return
        self._parts = self._find_parts()
        sizes = Counter()  # several files can belong together
        for part in self._parts:
            sizes[part.title] += part.size
        self.what.setText("\n".join(f"{title}, {amount(size)}" for title, size in sizes.items()) or "Nothing is missing.")
        self.button.setText(f"{self._verb} {amount(sum(part.size for part in self._parts))}")
        self.button.setVisible(bool(self._parts))

    def _click(self):
        if self._running:
            self._stop.set()  # the download ends with an error, which _ended shows
            self.button.setText("Pausing...")
            return
        self.refresh()  # the terminal may have downloaded something meanwhile
        if not self._parts:
            return self.finished.emit()
        self._running = True
        self._stop.clear()
        self._since, self._first = time.monotonic(), None
        self.button.setText("Pause download")
        self.bar.setValue(0)
        self.bar.show()
        self.note.say("Connecting...")
        Job(self, lambda parts=self._parts: self._fetch(parts), lambda _: self._ended(""), self._ended)

    def _fetch(self, parts: list[Part]):
        for part in parts:
            part.fetch(on_progress=lambda done, total, title=part.title: self._progress.emit(title, done, total),
                       cancelled=self._stop.is_set)

    def _show_progress(self, title: str, done: int, total: int):
        if self._first is None or title != self._first[0]:
            self._since, self._first = time.monotonic(), (title, done)
        self.bar.setValue(round(1000 * done / total) if total else 0)
        text = f"{title}: {amount(done)} of {amount(total)}"
        seconds, fetched = time.monotonic() - self._since, done - self._first[1]
        if seconds > 3 and fetched > 0:
            left = (total - done) * seconds / fetched
            text += f", about {round(left / 60)} minutes left" if left > 90 else ", about a minute left"
        self.note.say(text)

    def _ended(self, problem: str):
        self._running = False
        paused = self._stop.is_set()
        self.bar.setVisible(paused)
        self.refresh()
        if not self._parts:
            self.note.say("Everything is downloaded.")
            self.finished.emit()
        elif paused:
            self.button.setText("Continue download")
            self.note.say("Paused. What is already here is kept.")
        else:  # without a problem, something else is wanted now
            self.note.say(problem, problem=True)
            if problem:
                self.button.setText("Try again")
