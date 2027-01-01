"""The bar at the top of the window: its name, the settings, light or dark, and the usual three buttons."""

import math
import os

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QAbstractButton, QFrame, QHBoxLayout, QLabel

from config import ASSETS_DIR


class CaptionButton(QAbstractButton):
    """Looks like the buttons Windows draws, in both color themes."""

    def __init__(self, icon: str, name: str, on_click):
        super().__init__()
        self.icon, self.dark = icon, True
        self.setFixedSize(46, 32)
        self.setToolTip(name)
        self.setAccessibleName(name.partition(" (")[0])
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        own = icon in ("settings", "theme")  # the others have keys in Windows itself
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus if own else Qt.FocusPolicy.NoFocus)
        self.clicked.connect(lambda: on_click())

    def paintEvent(self, event):
        painter = QPainter(self)
        ink = QColor("#F5F5F7" if self.dark else "#1D1D1F")
        closing = self.icon == "close" and (self.underMouse() or self.isDown())
        if closing:
            painter.fillRect(self.rect(), QColor(196, 43, 28) if self.isDown() else QColor(232, 17, 35))
            ink = QColor("#FFFFFF")
        elif self.underMouse() or self.isDown():
            painter.fillRect(self.rect(), QColor(ink.red(), ink.green(), ink.blue(), 35 if self.isDown() else 20))
        painter.setPen(QPen(ink, 1))
        if self.hasFocus():
            painter.setPen(QPen(QColor("#00F5D4" if self.dark else "#007083"), 2))
            painter.drawRect(self.rect().adjusted(2, 2, -2, -2))
            painter.setPen(QPen(ink, 1))
        painter.translate(23, 16)
        getattr(self, f"_{self.icon}")(painter, ink)

    def _minimize(self, painter, ink):
        painter.drawLine(-5, 0, 5, 0)

    def _maximize(self, painter, ink):
        if self.window().isMaximized():
            painter.drawRect(-3, -5, 7, 7)
            painter.drawRect(-5, -3, 7, 7)
        else:
            painter.drawRect(-5, -5, 9, 9)

    def _close(self, painter, ink):
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.drawLine(-4, -4, 4, 4)
        painter.drawLine(4, -4, -4, 4)

    def _theme(self, painter, ink):
        """A sun in the dark, a moon in the light: what a click brings."""
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.dark:
            painter.drawEllipse(QPointF(0, 0), 3, 3)
            for _ in range(8):
                painter.drawLine(QPointF(0, -5), QPointF(0, -6.5))
                painter.rotate(45)
        else:
            moon, shade = QPainterPath(), QPainterPath()
            moon.addEllipse(QRectF(-5, -5, 10, 10))
            shade.addEllipse(QRectF(-1.5, -6.5, 9, 9))
            painter.fillPath(moon.subtracted(shade), ink)

    def _settings(self, painter, ink):
        """A gear with eight teeth."""
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        corners = [(tooth * 45 + turn, reach) for tooth in range(8)
                   for turn, reach in ((-15, 4.8), (-9, 6.6), (9, 6.6), (15, 4.8))]
        painter.drawPolygon([QPointF(reach * math.cos(math.radians(turn)), reach * math.sin(math.radians(turn)))
                             for turn, reach in corners])
        painter.drawEllipse(QPointF(0, 0), 2, 2)


class TitleBar(QFrame):
    settings_clicked = pyqtSignal()
    theme_clicked = pyqtSignal()

    def __init__(self, window):
        super().__init__()
        self.setFixedHeight(32)
        logo = QLabel()
        picture = QPixmap(os.path.join(ASSETS_DIR, "logo.png"))
        picture.setDevicePixelRatio(picture.width() / 18)
        logo.setPixmap(picture)
        name = QLabel("Markus.")
        name.setObjectName("brand")
        self.buttons = [
            CaptionButton("settings", "Settings (Ctrl+,)", self.settings_clicked.emit),
            CaptionButton("theme", "Switch between dark and light", self.theme_clicked.emit),
            CaptionButton("minimize", "Minimize", window.showMinimized),
            CaptionButton("maximize", "Maximize or restore", self.toggle_size),
            CaptionButton("close", "Close", window.close),
        ]
        line = QHBoxLayout(self)
        line.setContentsMargins(16, 0, 0, 0)
        line.setSpacing(0)
        line.addWidget(logo)
        line.addSpacing(8)
        line.addWidget(name)
        line.addStretch()
        for button in self.buttons:
            line.addWidget(button)

    def apply(self, s: dict):
        for button in self.buttons:
            button.dark = s["theme"] == "dark"
            button.update()

    def toggle_size(self):
        window = self.window()
        window.showNormal() if window.isMaximized() else window.showMaximized()

    def mouseDoubleClickEvent(self, event):
        self.toggle_size()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.MouseButton.LeftButton and not self.window().isMaximized():
            self.window().windowHandle().startSystemMove()
