"""Slow work beside the window."""

import threading

from PyQt6 import sip
from PyQt6.QtCore import QObject, pyqtSignal

_running = set()  # a page that goes away must not take a job away from its thread


class Job(QObject):
    """Runs work in its own thread and calls done with its result, or failed with a sentence, in the window's thread."""

    _over = pyqtSignal(object, object)

    def __init__(self, owner, work, done, failed):
        """Nothing is called when the owner, a widget, is gone by then."""
        super().__init__()
        self._owner, self._work, self._done, self._failed = owner, work, done, failed
        self._over.connect(self._finish)
        _running.add(self)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        try:
            result = self._done, self._work()
        except Exception as problem:
            result = self._failed, str(problem) or type(problem).__name__
        self._over.emit(*result)

    def _finish(self, then, value):
        self._thread.join()  # it can still be inside emit(), which crashes when this object is gone
        _running.discard(self)
        self.deleteLater()
        if not sip.isdeleted(self._owner):
            then(value)
