"""The assistant's face, live: the avatar, or the ring when there is none."""

import ctypes
from functools import lru_cache

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QImage, QPainter
from PyQt6.QtWidgets import QStackedWidget

from features.avatar import AvatarError, AvatarRenderer, _ease, pick
from ui.live import Live
from ui.ring import RadialSpectrumWidget

SIZES = (512, 768, 1024)  # pixels the avatar is drawn with. Anything between them is scaled
LOOKS_FOR = 3.0  # seconds she keeps looking at a pointer that rests


def animated() -> bool:
    """Whether animations are switched on in the Windows settings."""
    on = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)  # SPI_GETCLIENTAREAANIMATION
    return bool(on.value)


def calm(s: dict) -> bool:
    return s["motion"] == "reduced" or not animated()


@lru_cache(maxsize=1)
def soft_edges(size: int) -> QImage:
    """How visible each part of the picture is. Her shoulders end softly, not at a cut."""
    rise = np.minimum(np.arange(size) / (size * 0.16), 1)
    seen = np.minimum(rise, rise[::-1]) * rise[::-1, None] * np.minimum(rise * 2, 1)[:, None]
    return QImage((seen * 255).astype(np.uint8).tobytes(), size, size, size, QImage.Format.Format_Alpha8).copy()


class StillAvatar(AvatarRenderer):
    """An avatar of which nothing moves but the expression and the mouth."""

    def __init__(self, name: str, size: int):
        super().__init__(name, size)
        super().frame(0, 0)  # takes up her pose

    def frame(self, seconds: float, mouth: float) -> np.ndarray:
        self._model.LoadParameters()
        self._model.UpdateExpression(seconds)
        _ease(self._mouth, mouth, 10, seconds)
        return self._draw(self._mouth[0])


class Portrait(Live):
    """The avatar. It blinks, breathes, speaks, looks at the pointer and shows moods."""

    failed = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(160, 144)
        self._avatar, self._drawn, self._mood = None, None, "neutral"
        self._wanted = ()  # the avatar's name, and whether it stands still
        self._open = None  # what is open now: _wanted and the size
        self._picture = QImage()
        self._pointer, self._rested = QPointF(), LOOKS_FOR

    def show_avatar(self, name: str, still: bool):
        self._wanted = name, still
        self._timer.setInterval(100 if still else 30)
        self.update()

    def set_mood(self, mood: str):
        self._mood = mood
        if self._avatar:
            self._avatar.set_mood(mood)

    def gesture(self):
        if self._avatar and not self._wanted[1]:
            self._avatar.gesture()

    def step(self, seconds: float) -> bool:
        try:
            self._prepare()
            if not self._wanted[1]:
                self._avatar.look(*self._gaze(seconds))
            mouth = 0.0 if self.state == "LISTENING" else self.level  # the microphone must not move her mouth
            pixels = self._avatar.frame(seconds, mouth)
        except Exception as e:  # also what a graphics driver may raise at any time
            self.close_avatar()
            self.failed.emit(str(e) if isinstance(e, AvatarError) else f"The avatar cannot be drawn ({e}).")
            return False
        size = len(pixels)
        picture = QImage(pixels, size, size, QImage.Format.Format_RGBA8888)
        self._picture = picture.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        painter = QPainter(self._picture)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        painter.drawImage(0, 0, soft_edges(size))
        painter.end()
        return True

    def _prepare(self):
        """Open the avatar in the right size. The first time takes seconds, because the driver prepares itself."""
        shown = self._side() * self.devicePixelRatioF()
        wanted = (*self._wanted, next((size for size in SIZES if size >= shown * 0.85), SIZES[-1]))
        if wanted != self._open:
            self.close_avatar()
            name, still, size = wanted
            self._avatar = (StillAvatar if still else AvatarRenderer)(name, size)
            self._avatar.set_mood(self._mood)
            self._open = wanted

    def _gaze(self, seconds: float) -> tuple[float, float]:
        """Towards the pointer while it moves, and back to the user when it rests."""
        pointer = QCursor.pos().toPointF()
        self._rested = 0.0 if pointer != self._pointer else self._rested + seconds
        self._pointer = pointer
        if self._rested > LOOKS_FOR:
            return 0.0, 0.0
        away = (pointer - self.mapToGlobal(QPointF(self.rect().center()))) / max(self._side(), 1)
        return away.x(), -away.y()

    def _side(self) -> int:
        return min(self.width(), self.height())

    def draw(self, painter: QPainter):
        if self._picture.isNull():
            return self._draw_shadow(painter)
        side = self._side()
        place = QRectF((self.width() - side) / 2, self.height() - side, side, side)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(place, self._picture)

    def _draw_shadow(self, painter: QPainter):
        """Someone is coming: opening the avatar takes seconds the first time."""
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(128, 128, 134, 60))
        painter.translate(self.width() / 2, self.height())
        painter.scale(self._side() / 100, self._side() / 100)
        painter.drawEllipse(QPointF(0, -52), 21, 24)
        painter.drawChord(QRectF(-38, -24, 76, 48), 0, 180 * 16)

    def close_avatar(self):
        if self._avatar:
            self._avatar.close()
        self._avatar = self._open = None


class Face(QStackedWidget):
    """Shows what the core reports, in the way the settings ask for."""

    failed = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.ring, self.portrait = RadialSpectrumWidget(), Portrait()
        self.addWidget(self.ring)
        self.addWidget(self.portrait)
        self.portrait.failed.connect(self._use_ring)
        self._broken = None  # the avatar that could not be shown
        self._answering = False

    def _use_ring(self, reason: str):
        self._broken = self.portrait._wanted
        self.setCurrentWidget(self.ring)
        self.failed.emit(f"{reason} Until then you see the ring.")

    def apply(self, s: dict):
        self.ring.set_theme(s["theme"] == "dark")
        self.portrait.show_avatar(pick(s), calm(s))
        ring = s["mode"] == "ring" or self.portrait._wanted == self._broken
        self.setCurrentWidget(self.ring if ring else self.portrait)

    def retry(self, s: dict):
        """After a download."""
        self._broken = None
        self.apply(s)

    def on_event(self, kind: str, value):
        for view in (self.ring, self.portrait):
            if kind == "state":
                view.set_state(value)
            elif kind == "level":
                view.set_level(value)
        if kind == "mood":
            self.portrait.set_mood(value)
        elif kind == "word" and not self._answering:
            self.portrait.gesture()
        self._answering = kind == "word" or (self._answering and kind not in ("answer", "heard"))
        if kind == "heard":
            self.portrait.set_mood("neutral")
