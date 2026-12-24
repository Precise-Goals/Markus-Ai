"""Controls for the settings. Each one saves at once and says next to itself when a value is not possible."""

from PyQt6.QtCore import QPointF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter, QPen
from PyQt6.QtWidgets import (QButtonGroup, QComboBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                             QVBoxLayout, QWidget)

import settings


def not_saved(problem: OSError) -> str:
    return (f"This could not be saved ({problem.strerror}). Close other programs that use "
            f"{settings.DATA_ROOT}, then try again.")


class Note(QLabel):
    """A line of help, or what went wrong. It takes no room while it is empty."""

    def __init__(self):
        super().__init__(wordWrap=True)
        self.say("")

    def say(self, text: str, problem: bool = False):
        self.setText(text)
        self.setVisible(bool(text))
        self.setObjectName("problem" if problem else "muted")
        self.style().polish(self)


def spoken(choice) -> str:
    """How a choice is shown: "neerja-female-indian" is Neerja, female, Indian."""
    if isinstance(choice, bool):
        return "On" if choice else "Off"
    if choice == "ascii":
        return "ASCII"
    first, *others = str(choice).split("-")
    others = [word.title() if word in ("indian", "hindi") else word for word in others]
    return ", ".join([first[:1].upper() + first[1:], *others])


class Choice(QComboBox):
    """One of many. The mouse wheel scrolls the page and never changes the value by accident."""

    picked = pyqtSignal(object)

    def __init__(self, choices):
        super().__init__()
        self.set_choices(choices)
        self.activated.connect(lambda _: self.picked.emit(self.currentData()))

    def set_choices(self, choices):
        """choices can also be a dict with the name of each choice."""
        self.clear()
        for choice in choices:
            self.addItem(choices[choice] if isinstance(choices, dict) else spoken(choice), choice)

    def show_value(self, value):
        self.setCurrentIndex(self.findData(value))

    def wheelEvent(self, event):
        event.ignore()

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(self.palette().text().color(), 1.5, cap=Qt.PenCapStyle.RoundCap))
        painter.translate(self.width() - 20, self.height() / 2)
        painter.drawPolyline([QPointF(-4, -2), QPointF(0, 2), QPointF(4, -2)])


class Segments(QWidget):
    """One of a few, all visible. choices can also be a dict with the name of each choice."""

    picked = pyqtSignal(object)

    def __init__(self, choices):
        super().__init__()
        line = QHBoxLayout(self)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        self._buttons, group = {}, QButtonGroup(self)
        for choice in choices:
            text = choices[choice] if isinstance(choices, dict) else spoken(choice)
            button = self._buttons[choice] = QPushButton(text, checkable=True)
            group.addButton(button)
            line.addWidget(button)
        line.addStretch()
        self.setFocusProxy(next(iter(self._buttons.values())))
        group.buttonClicked.connect(lambda button: self.picked.emit(
            next(choice for choice, known in self._buttons.items() if known is button)))

    def show_value(self, value):
        self._buttons[value].setChecked(True)

    def setAccessibleName(self, name: str):
        for button in self._buttons.values():
            button.setAccessibleName(f"{name}: {button.text()}")


class Line(QLineEdit):
    """A short text. It is saved when the user leaves the field or presses Enter."""

    picked = pyqtSignal(object)

    def __init__(self, longest: int):
        super().__init__(maxLength=longest)
        self.editingFinished.connect(lambda: self.picked.emit(self.text()))

    def show_value(self, value: str):
        if self.text() != value:
            self.setText(value)


class Notes(QPlainTextEdit):
    """A text of a few lines."""

    picked = pyqtSignal(object)

    def __init__(self, longest: int):
        super().__init__()
        self._longest = longest
        self.setTabChangesFocus(True)
        self.setFixedHeight(88)
        self.textChanged.connect(self._shorten)

    def _shorten(self):
        if len(self.toPlainText()) > self._longest:
            cursor = self.textCursor()
            place = min(cursor.position(), self._longest)
            self.setPlainText(self.toPlainText()[:self._longest])
            cursor.setPosition(place)
            self.setTextCursor(cursor)

    def show_value(self, value: str):
        if self.toPlainText() != value:
            self.setPlainText(value)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        if event.reason() not in (Qt.FocusReason.ActiveWindowFocusReason, Qt.FocusReason.PopupFocusReason):
            self.picked.emit(self.toPlainText())


def control_for(key: str) -> QWidget:
    rule = settings.SETTINGS[key]
    choices = (True, False) if isinstance(rule.default, bool) else rule.choices
    if choices:
        return Segments(choices) if len(choices) < 4 else Choice(choices)
    return Notes(rule.longest) if rule.longest > 160 else Line(rule.longest)


class Field(QWidget):
    """One setting: its name, a control that fits its values, and a line of help or what went wrong."""

    saved = pyqtSignal(dict)

    def __init__(self, key: str, title: str, help: str | dict = "", control: QWidget | None = None):
        """help can also be a dict with a sentence for each value."""
        super().__init__()
        self.key, self._title, self._help = key, title, help
        self._value, self._wrong = None, False
        self.control = control_for(key) if control is None else control  # an empty list counts as false
        self.control.setAccessibleName(title)
        self.control.picked.connect(self._save)
        if isinstance(self.control, (Line, Notes)):
            self.control.textChanged.connect(lambda: self._wrong and self._say())
        name = QLabel(title)
        name.setObjectName("field")
        name.setBuddy(self.control)
        self.note = Note()
        lines = QVBoxLayout(self)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(8)
        for part in (name, self.control, self.note):
            lines.addWidget(part)

    def show_value(self, value):
        """Also called when the setting was changed elsewhere, so what someone is typing here stays."""
        if value == self._value or self.typing():
            return
        self._value = value
        self.control.show_value(value)
        self._say()

    def typing(self) -> bool:
        return (isinstance(self.control, (Line, Notes)) and self.control.hasFocus()
                and self._value is not None and self._text() != self._value)

    def _text(self) -> str:
        return self.control.text() if isinstance(self.control, Line) else self.control.toPlainText()

    def _save(self, value):
        if value == self._value and not self._wrong:
            return
        try:
            s = settings.update(**{self.key: value})
        except ValueError as problem:
            return self._say(str(problem).replace(self.key, self._title))
        except OSError as problem:
            return self._say(not_saved(problem))
        self._value = s[self.key]
        self.control.show_value(self._value)
        self._say()
        self.saved.emit(s)

    def _say(self, problem: str = ""):
        self._wrong = bool(problem)
        help = self._help.get(self._value, "") if isinstance(self._help, dict) else self._help
        self.note.say(problem or help, problem=self._wrong)
