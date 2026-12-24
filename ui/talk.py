"""The page where the user and the assistant talk: her face, what she is doing, and the words."""

from collections import deque

from PyQt6.QtCore import QDateTime, QLocale, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QTextBlockFormat, QTextCharFormat, QTextCursor
from PyQt6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QSizePolicy, QStackedWidget, QTextEdit, QVBoxLayout,
                             QWidget)

from features.terminal_face import STATES
from ui import theme
from ui.face import Face

USER, ANSWER = 0, 1  # who said a line


class Sound(QWidget):
    """A few bars that show the last moments of sound: the user's voice, or hers."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(QSize(36, 20))
        self._levels = deque([0.0] * 6, 6)
        self._color = QColor()

    def set_color(self, color: str):
        self._color = QColor(color)
        self.update()

    def add(self, level: float):
        self._levels.append(level)
        self.update()

    def clear(self):
        self._levels.extend([0.0] * 6)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        for i, level in enumerate(self._levels):
            height = 4 + 16 * level
            painter.drawRoundedRect(QRectF(i * 6 + 1.5, (20 - height) / 2, 3, height), 1.5, 1.5)


class Words(QTextEdit):
    """The conversation. The latest exchange is bright, everything before it is dim."""

    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setTabChangesFocus(True)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                     | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setAccessibleName("Conversation")
        self.document().setMaximumBlockCount(400)
        self._colors, self._end = theme.DARK, 0
        self.verticalScrollBar().rangeChanged.connect(self._follow)

    def apply(self, colors: dict, plain: bool):
        self._colors = colors
        self.setFont(theme.console_font() if plain else QFont())
        self._color_everything()

    def heard(self, text: str):
        self._begin(USER, text)
        self._color_everything()
        self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def word(self, piece: str, first: bool):
        if first:
            self._begin(ANSWER, piece.lstrip())
        else:
            self._add(piece)

    def _begin(self, who: int, text: str):
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        layout = QTextBlockFormat()
        layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.setTopMargin(16 if who == USER else 4)
        if self.document().isEmpty():
            layout.setTopMargin(0)
            cursor.setBlockFormat(layout)
        else:
            cursor.insertBlock(layout)
        cursor.block().setUserState(who)
        cursor.setBlockCharFormat(self._look(who, latest=True))
        self._add(text)

    def _add(self, text: str):
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text, cursor.blockCharFormat())

    def _follow(self, _, end: int):
        """Keep the newest words in view, unless the user scrolled up to read."""
        bar = self.verticalScrollBar()
        if bar.value() >= self._end - 4:
            bar.setValue(end)
        self._end = end

    def _look(self, who: int, latest: bool) -> QTextCharFormat:
        look = QTextCharFormat()
        look.setProperty(QTextCharFormat.Property.FontPixelSize, 20 if who == ANSWER else 14)
        look.setForeground(QColor(self._colors["text" if who == ANSWER and latest else "muted"]))
        return look

    def _color_everything(self):
        block, latest = self.document().lastBlock(), True
        while block.isValid():
            who = block.userState()
            cursor = QTextCursor(block)
            cursor.select(QTextCursor.SelectionType.BlockUnderCursor)
            cursor.mergeCharFormat(self._look(who, latest))
            cursor.mergeBlockCharFormat(self._look(who, latest))
            latest = latest and who != USER
            block = block.previous()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space:
            event.ignore()  # it wakes the assistant. Page down scrolls too
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.verticalScrollBar().value():  # lines leave softly at the top
            back = QColor(self._colors["back"])
            fade = QLinearGradient(0, 0, 0, 24)
            fade.setColorAt(0, back)
            back.setAlpha(0)
            fade.setColorAt(1, back)
            QPainter(self.viewport()).fillRect(0, 0, self.width(), 24, fade)


class TalkPage(QWidget):
    typed = pyqtSignal(str)
    woken = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._name, self._state, self._awake, self._answering = "", "STANDBY", False, False
        self.face, self.sound, self.words = Face(), Sound(), Words()
        self.face.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.status, self.title, self.clock = QLabel(), QLabel(), QLabel()
        for label, name in ((self.status, "status"), (self.title, "title"), (self.clock, "clock")):
            label.setObjectName(name)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        welcome = QWidget()
        lines = QVBoxLayout(welcome)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.addWidget(self.title)
        lines.addWidget(self.clock)
        lines.addStretch()
        self.below = QStackedWidget()  # the greeting makes room for the conversation, and her face stays in place
        self.below.addWidget(welcome)
        self.below.addWidget(self.words)
        self.input, self._sent = QLineEdit(maxLength=2000), ""
        self.input.returnPressed.connect(self._send)
        self.wake = theme.button("Talk", self.woken.emit, "main")
        self.wake.setToolTip("Talk (Space)")
        self.wake.hide()
        row = QHBoxLayout()
        row.setSpacing(8)
        for widget in (self.input, theme.button("Send", self._send), self.wake):
            row.addWidget(widget)
        column = QWidget(maximumWidth=720)
        words = QVBoxLayout(column)
        words.setContentsMargins(0, 0, 0, 0)
        words.setSpacing(12)
        words.addWidget(self.below)
        words.addLayout(row)

        doing = QHBoxLayout()
        doing.setSpacing(8)
        doing.addStretch()
        doing.addWidget(self.sound)
        doing.addWidget(self.status)
        doing.addStretch()
        middle = QHBoxLayout()
        middle.addStretch(1)
        middle.addWidget(column, 100)
        middle.addStretch(1)
        page = QVBoxLayout(self)
        page.setContentsMargins(24, 8, 24, 24)
        page.setSpacing(12)
        page.addWidget(self.face, 1)
        page.addLayout(doing)
        page.addLayout(middle)

        self._minute = QTimer(self, interval=1000, timeout=self._show_time)
        self._show_time()

    def apply(self, s: dict):
        self._name = s["ai_name"]
        self.title.setText(f"Welcome back, {s['username']}" if s["username"] else "Welcome")
        self.input.setPlaceholderText(f"Type to {self._name}")
        self.input.setAccessibleName(f"Message to {self._name}")
        self.words.apply(theme.colors(s), plain=s["mode"] == "ascii")
        self.status.setFont(theme.console_font() if s["mode"] == "ascii" else QFont())
        self.sound.setVisible(s["mode"] != "ascii")  # that view is just the face and simple text
        self.sound.set_color(theme.colors(s)["accent"])
        self.face.apply(s)
        self._show_state()

    def on_event(self, kind: str, value):
        self.face.on_event(kind, value)
        if kind == "state":
            self._state = value
            self._awake = self._awake or value != "STANDBY"
            self.sound.clear()
            self._show_state()
        elif kind == "level":
            self.sound.add(value)
        elif kind in ("heard", "word"):
            self.below.setCurrentWidget(self.words)
            self._minute.stop()
            self._awake = True
            if kind == "heard":
                self.words.heard(value)
                if value == self._sent:
                    self._release(taken=True)
            else:
                self.words.word(value, first=not self._answering)
            self._answering = kind == "word"
        elif kind == "answer":
            self._answering = False
        elif kind == "error":
            self._release()

    def _send(self):
        text = " ".join(self.input.text().split())
        if text and not self.input.isReadOnly():
            self._sent = text
            self.input.setText(text)
            self.input.setReadOnly(True)  # it stays visible until the assistant takes it
            self.typed.emit(text)

    def _release(self, taken: bool = False):
        self.input.setReadOnly(False)
        if taken:
            if self.input.text() == self._sent:
                self.input.clear()
            self._sent = ""

    @property
    def resting(self) -> bool:
        """She stopped listening after a long silence."""
        return self._awake and self._state == "STANDBY"

    def ended(self):
        """The conversation could not start."""
        self._awake = False
        self._release()
        self.wake.hide()
        self.status.setText(f"{self._name} is not running")

    def _show_state(self):
        doing = STATES[self._state] if self._awake else "waking up"
        self.status.setText(f"{self._name} is {doing}")
        self.wake.setVisible(self.resting)

    def _show_time(self):
        now = QDateTime.currentDateTime()
        self.clock.setText(QLocale().toString(now, "dddd, d MMMM") + "   " + now.toString("hh:mm AP"))

    def showEvent(self, event):
        super().showEvent(event)
        if self.below.currentWidget() is not self.words:
            self._minute.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.below.setFixedHeight(min(max(self.height() // 4, 104), 220))
