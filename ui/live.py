"""Something that moves, but costs nothing while nobody can see it."""

from PyQt6.QtCore import QElapsedTimer, QTimer
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QWidget


class Live(QWidget):
    """Subclasses move on in step() and paint in draw().

    Painting starts the timer for the next step. A hidden or minimized window is not painted, so it stops there,
    and goes on when Windows asks for a new picture."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state, self.level = "STANDBY", 0.0
        self._clock = QElapsedTimer()
        self._timer = QTimer(self, singleShot=True, interval=30, timeout=self._tick)

    def set_state(self, state: str):
        self.state, self.level = state, 0.0
        self.update()

    def set_level(self, level: float):
        self.level = level
        self.update()

    def step(self, seconds: float) -> bool:
        """Move on by this much time. Returns whether there is more to come."""
        raise NotImplementedError

    def draw(self, painter: QPainter):
        raise NotImplementedError

    def _tick(self):
        if not self.isVisible() or self.window().isMinimized():
            return
        moving = self._clock.isValid()
        if self.step(self._clock.restart() / 1000 if moving else 0.0):
            if not moving:
                self._clock.start()
            self.update()
        else:
            self._clock.invalidate()  # the next movement starts from rest

    def paintEvent(self, event):
        if not self._timer.isActive():
            self._timer.start()
        self.draw(QPainter(self))
