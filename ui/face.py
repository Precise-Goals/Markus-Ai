"""The assistant's face, live: the avatar, the same avatar drawn with characters, or the ring."""

import ctypes
from functools import lru_cache

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QImage, QPainter
from PyQt6.QtWidgets import QStackedWidget

from features.ascii_art import to_ascii, to_picture
from features.avatar import AVATARS, AvatarError, AvatarRenderer, _ease, installed, pick
from ui.live import Live
from ui.ring import RadialSpectrumWidget

SIZES = (512, 768, 1024)  # pixels the avatar is drawn with. Anything between them is scaled
ROWS = (24, 46)  # fewer are hard to read as a face, more are too small to read as characters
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


def on_light(codes: np.ndarray, colors: np.ndarray, cell: int, style: str) -> np.ndarray:
    """The ASCII picture for the light window: dark ink on its background."""
    back = np.array((0xF5, 0xF5, 0xF7))
    peak = np.maximum(colors.max(2, keepdims=True), 1).astype(np.float32)
    dark = (330 - peak) * 0.75  # what shines on black is the darkest here
    ink = {"full": colors / peak * dark, "mono": np.array((0, 0.75, 0.88)) * dark, "none": np.full(colors.shape, 40)}[style]
    return (back - to_picture(codes, (back - ink).astype(np.uint8), cell, "full")).astype(np.uint8)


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
    """The avatar, as it is or drawn with characters. It speaks, looks at the pointer and shows moods."""

    failed = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(160, 144)
        self._avatar, self._drawn, self._mood = None, None, "neutral"
        self._wanted = ()  # the avatar's name, and whether it stands still
        self._open = None  # what is open now: _wanted and the size
        self._picture = QImage()
        self._draw_ascii, self._style, self._codes = None, "", None  # how to draw it with characters, if at all
        self._pointer, self._rested = QPointF(), LOOKS_FOR

    def show_avatar(self, name: str, still: bool, ascii_style: str, dark: bool):
        """ascii_style is how to color the characters, or "" for the avatar as it is."""
        self._wanted, self._style = (name, still), ascii_style
        self._draw_ascii = to_picture if dark else on_light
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
        self._picture = self._ascii(pixels) if self._style else self._soft(pixels)
        return True

    def _ascii(self, pixels: np.ndarray) -> QImage:
        """Drawn for the exact pixels of the screen, so the characters are sharp."""
        shown = self._side() * self.devicePixelRatioF()
        rows = min(max(self._side() // 10, ROWS[0]), ROWS[1])
        self._codes, colors = to_ascii(pixels, rows, self._codes)
        drawn = self._draw_ascii(self._codes, colors, max(int(shown / rows) // 2 * 2, 4), self._style)
        return QImage(drawn, *drawn.shape[1::-1], drawn.shape[1] * 3, QImage.Format.Format_RGB888).copy()

    @staticmethod
    def _soft(pixels: np.ndarray) -> QImage:
        size = len(pixels)
        picture = QImage(pixels, size, size, QImage.Format.Format_RGBA8888)
        picture = picture.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
        painter = QPainter(picture)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        painter.drawImage(0, 0, soft_edges(size))
        painter.end()
        return picture

    def _prepare(self):
        """Open the avatar in the right size. The first time takes seconds, because the driver prepares itself."""
        shown = self._side() * self.devicePixelRatioF()
        size = SIZES[0] if self._style else next((size for size in SIZES if size >= shown * 0.85), SIZES[-1])
        wanted = (*self._wanted, size)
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
        side, screen = self._side(), self.devicePixelRatioF()
        if self._style:
            side = self._picture.width() / screen
        left = round((self.width() - side) / 2 * screen) / screen  # on whole pixels of the screen
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not self._style)
        painter.drawImage(QRectF(left, self.height() - side, side, side), self._picture)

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
        self._absent = False  # because it is not on this computer
        self._answering = False

    def _use_ring(self, reason: str):
        self._broken, name = self.portrait._wanted, self.portrait._wanted[0]
        self._absent = not installed(name)
        if self._absent:
            reason = f"{AVATARS[name].title} is not on this computer yet. Download it in the settings, under Persona."
        self.setCurrentWidget(self.ring)
        self.failed.emit(f"{reason} Until then you see the ring.")

    def apply(self, s: dict):
        self.ring.set_theme(s["theme"] == "dark")
        self.portrait.show_avatar(pick(s), calm(s), s["ascii_color"] if s["mode"] == "ascii" else "",
                                  s["theme"] == "dark")
        if self._absent and installed(pick(s)):  # it was downloaded meanwhile
            self._broken, self._absent = None, False
        self.setCurrentWidget(self.ring if s["mode"] == "ring" or self.broken else self.portrait)

    @property
    def broken(self) -> bool:
        """The avatar the user wants cannot be shown."""
        return self._broken is not None and self.portrait._wanted == self._broken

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
