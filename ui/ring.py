"""The ring of bars that shows what Markus is doing."""

import math

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPaintEvent, QPen, QRadialGradient
from PyQt6.QtWidgets import QWidget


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
