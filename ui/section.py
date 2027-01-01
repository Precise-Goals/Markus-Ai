"""One part of the settings page."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

import settings
from ui.fields import Field


class Section(QScrollArea):
    """One part of the settings: its fields, and whatever else belongs to it."""

    name = ""
    saved = pyqtSignal(dict)

    def __init__(self, core):
        super().__init__()
        self.core = core  # app.CoreThread, for what only the running conversation can do
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        page, column = QWidget(), QWidget(maximumWidth=600)
        around = QHBoxLayout(page)
        around.setContentsMargins(24, 0, 24, 32)
        around.addWidget(column, 100)
        around.addStretch(1)
        self.lines = QVBoxLayout(column)
        self.lines.setContentsMargins(0, 0, 0, 0)
        self.lines.setSpacing(24)
        title = QLabel(self.name)
        title.setObjectName("heading")
        self.lines.addWidget(title)
        self.fields = []
        self.build()
        self.lines.addStretch()
        self.setWidget(page)

    def build(self):
        """Add everything to self.lines."""
        raise NotImplementedError

    def add_field(self, key: str, title: str, help=None, **options) -> Field:
        field = Field(key, title, settings.SETTINGS[key].help if help is None else help, **options)
        field.saved.connect(self.saved)
        self.fields.append(field)
        self.lines.addWidget(field)
        return field

    def add_group(self, title: str, *parts):
        """Several widgets that belong together, below their name."""
        name = QLabel(title)
        name.setObjectName("field")
        group = QVBoxLayout()
        group.setSpacing(8)
        for part in (name, *parts):
            group.addWidget(part, alignment=Qt.AlignmentFlag.AlignLeft if isinstance(part, QPushButton)
                            else Qt.AlignmentFlag(0))
        self.lines.addLayout(group)

    def opened(self):
        """The user came to this section. Load here what takes time."""

    def apply(self, s: dict):
        for field in self.fields:
            field.show_value(s[field.key])
