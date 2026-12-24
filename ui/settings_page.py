"""The settings, as a page of the window."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QStackedWidget, QVBoxLayout, QWidget

from features.avatar import AVATARS, installed, pick
from ui import theme
from ui.face import Face
from ui.section import Section


PERSONAS = {
    "partner": "A loyal friend: warm, confident and direct",
    "cheerful": "Bubbly and upbeat, and celebrates good news with you",
    "calm": "Gentle and patient, and never in a hurry",
    "professional": "Precise and polite, with little small talk",
    "witty": "Quick and playful, with dry humor",
}


class Look(Section):
    name = "Look"

    def build(self):
        self.add_field("mode", "Face")
        self.add_field("ascii_color", "Colors of the characters", "Used when the face is made of characters")
        self.add_field("theme", "Window colors", "")
        self.add_field("motion", "Motion", "Reduced keeps the avatar still, except for the mouth and the expression")


class Persona(Section):
    name = "Persona"

    def build(self):
        self.add_field("ai_name", "Name", "")
        self.add_field("gender", "Gender", "Also decides the automatic voice and avatar, and the Hindi verb forms")
        self.add_field("avatar", "Avatar", "Auto picks one that fits the gender")
        self.avatar_note = QLabel(wordWrap=True)
        self.lines.addWidget(self.avatar_note)
        self.add_field("persona", "Persona", PERSONAS)
        self.add_field("persona_notes", "Your own wishes",
                       "For example: call me captain, and end every answer with a question")
        self.add_field("username", "Your name", "")

    def apply(self, s: dict):
        super().apply(s)
        avatar = pick(s)
        self.avatar_note.setText(f"{AVATARS[avatar].title} is not on this computer yet. Run: markus-ai setup")
        self.avatar_note.setHidden(installed(avatar))


class SettingsPage(QWidget):
    saved = pyqtSignal(dict)
    closed = pyqtSignal()

    def __init__(self, core):
        super().__init__()
        self.names, self.pages = QListWidget(), QStackedWidget()
        self.names.setAccessibleName("Settings")
        self.names.setFixedWidth(168)
        self.preview = Face()
        self.preview.setFixedSize(168, 144)  # so that the smallest window shows all sections
        self.preview.setAccessibleName("Preview of the face")
        self.sections = [Look(core), Persona(core)]
        for section in self.sections:
            section.saved.connect(self.saved)
            self.names.addItem(section.name)
            self.pages.addWidget(section)
        self.names.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.names.setCurrentRow(0)
        side = QVBoxLayout()
        side.setSpacing(16)
        side.addWidget(theme.button("Go back", self.closed.emit), alignment=Qt.AlignmentFlag.AlignLeft)
        side.addWidget(self.names, 1)
        side.addWidget(self.preview)
        side.addSpacing(16)
        line = QHBoxLayout(self)
        line.setContentsMargins(24, 24, 0, 0)
        line.setSpacing(8)
        line.addLayout(side)
        line.addWidget(self.pages, 1)

    def apply(self, s: dict):
        for section in self.sections:
            section.apply(s)
        self.preview.apply(s)

    def showEvent(self, event):
        super().showEvent(event)
        self.preview.on_event("mood", "happy")

    def hideEvent(self, event):
        super().hideEvent(event)
        self.preview.portrait.close_avatar()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.closed.emit()
        else:
            super().keyPressEvent(event)
