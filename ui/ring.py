"""The ring of bars that shows what Markus is doing."""

import math
from collections import deque

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QRadialGradient

from ui.live import Live

BARS = 60
REST = 4.0  # length of a silent bar
MOMENT = 0.04  # seconds of sound in each bar
GLYPHS = {"SPEAKING": "ılı", "LISTENING": "●", "THINKING": "◌", "LOOKING": "◌", "STANDBY": "○"}


class RadialSpectrumWidget(Live):
    """The newest moment of sound is at the top, and older ones run down both sides."""

    def __init__(self, parent=None, is_dark_mode: bool = True):
        super().__init__(parent)
        self.is_dark_mode = is_dark_mode
        self.setMinimumSize(160, 144)
        self._heard = deque([0.0] * (BARS // 2 + 1), BARS // 2 + 1)
        self._bars = [REST] * len(self._heard)
        self._scale, self._since, self._turn = 1.0, 0.0, 0.0

    def set_theme(self, is_dark_mode: bool):
        self.is_dark_mode = is_dark_mode
        self.update()

    def step(self, seconds: float) -> bool:
        self._since += min(seconds, 0.2)
        while self._since >= MOMENT:
            self._since -= MOMENT
            self._heard.appendleft(self.level)
        ease = 1 - math.exp(-20 * seconds)
        self._scale += (1.0 + 0.14 * self.level - self._scale) * ease
        self._bars = [bar + (REST + 38 * level - bar) * ease for bar, level in zip(self._bars, self._heard)]
        busy = self.state in ("THINKING", "LOOKING")
        self._turn = (self._turn + seconds * 3) % math.tau if busy else 0.0
        return busy or any(self._heard) or max(self._bars) > REST + 0.1

    def draw(self, painter: QPainter):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(self.width() / 2, self.height() / 2)
        size = min(self.width() / 320, self.height() / 290, 1.6)
        painter.scale(size, size)

        accent = QColor(0, 245, 212) if self.is_dark_mode else QColor(0, 150, 174)
        center = QColor(10, 14, 18, 230) if self.is_dark_mode else QColor(245, 248, 250, 230)
        text = accent if self.is_dark_mode else QColor(0, 112, 131)
        if self.state == "STANDBY":
            text = QColor(161, 161, 166) if self.is_dark_mode else QColor(95, 95, 100)
        inner = 65.0 * self._scale

        pen = QPen(accent, 2.8, cap=Qt.PenCapStyle.RoundCap)
        busy = self.state in ("THINKING", "LOOKING")
        for i in range(BARS):
            angle = i / BARS * math.tau  # clockwise from the top
            length = self._bars[min(i, BARS - i)]
            if busy:  # a light that goes round says "working", without looking like sound
                pen.setColor(QColor(accent.red(), accent.green(), accent.blue(),
                                    round(255 - 190 * ((self._turn - angle) % math.tau) / math.tau)))
            painter.setPen(pen)
            x, y = math.sin(angle), -math.cos(angle)
            painter.drawLine(QPointF(x * (inner + 3), y * (inner + 3)),
                             QPointF(x * (inner + 3 + length), y * (inner + 3 + length)))

        painter.setPen(QPen(QColor(accent.red(), accent.green(), accent.blue(), 70), 1.6))
        painter.setBrush(center)
        painter.drawEllipse(QPointF(0, 0), inner, inner)
        if self.level:
            glow = QRadialGradient(0, 0, inner)
            for place, strength in ((0.0, 60), (0.8, 20), (1.0, 0)):
                glow.setColorAt(place, QColor(accent.red(), accent.green(), accent.blue(), round(strength * self.level)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(glow)
            painter.drawEllipse(QPointF(0, 0), inner - 2, inner - 2)

        font = QFont(self.font())
        font.setWeight(QFont.Weight.Medium)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.8)
        painter.setPen(text)
        font.setPixelSize(16)
        painter.setFont(font)
        painter.drawText(QRectF(-50, -22, 100, 22), Qt.AlignmentFlag.AlignCenter, GLYPHS[self.state])
        font.setPixelSize(12)
        painter.setFont(font)
        painter.drawText(QRectF(-65, 2, 130, 20), Qt.AlignmentFlag.AlignCenter, self.state)
