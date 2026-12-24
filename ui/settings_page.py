"""The settings, as a page of the window."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QListWidget, QStackedWidget, QVBoxLayout, QWidget

from ui import theme
from ui.section import Section


class Look(Section):
    name = "Look"

    def build(self):
        self.add_field("theme", "Window colors", "")


class SettingsPage(QWidget):
    saved = pyqtSignal(dict)
    closed = pyqtSignal()

    def __init__(self, core):
        super().__init__()
        self.names, self.pages = QListWidget(), QStackedWidget()
        self.names.setAccessibleName("Settings")
        self.names.setFixedWidth(168)
        self.sections = [Look(core)]
        for section in self.sections:
            section.saved.connect(self.saved)
            self.names.addItem(section.name)
            self.pages.addWidget(section)
        self.names.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.names.setCurrentRow(0)
        side = QVBoxLayout()
        side.setSpacing(16)
        side.addWidget(theme.button("Go back", self.closed.emit), alignment=Qt.AlignmentFlag.AlignLeft)
        side.addWidget(self.names)
        line = QHBoxLayout(self)
        line.setContentsMargins(24, 24, 0, 0)
        line.setSpacing(8)
        line.addLayout(side)
        line.addWidget(self.pages, 1)

    def apply(self, s: dict):
        for section in self.sections:
            section.apply(s)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.closed.emit()
        else:
            super().keyPressEvent(event)
