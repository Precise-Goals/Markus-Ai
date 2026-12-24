"""The first start: a name, a companion, and what has to be downloaded."""

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QStackedWidget, QVBoxLayout, QWidget

import settings
from Core.downloads import missing
from features.avatar import AVATARS, installed, pick
from ui import theme
from ui.avatar_offer import AvatarOffer
from ui.downloads import DownloadPanel
from ui.face import Face
from ui.fields import Field, Note, Segments, not_saved
from ui.models_section import missing_parts
from ui.settings_page import PERSONAS


ABOUT = {
    "haru": "A woman with a side ponytail and a striped scarf",
    "mao": "A young woman with a witch's hat",
    "ren": "A young man",
    "wanko": "A little dog",
}


def undecided(s: dict) -> bool:
    """Someone who does not want an avatar has chosen the ring."""
    return s["mode"] != "ring" and not installed(pick(s))


def needed() -> bool:
    s = settings.load()
    return not s["username"] or undecided(s) or bool(missing())


class Welcome(QWidget):
    """Asks only what is still open, and says when Markus can start."""

    saved = pyqtSignal(dict)
    ready = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._met = not undecided(settings.load()) and bool(settings.load()["username"])
        self.face, self.steps = Face(), QStackedWidget(maximumWidth=440)
        self.name_step = self._add_step("Welcome", self._build_name())
        self.companion_step = self._add_step("Choose your companion", self._build_companion())
        self.download_step = self._add_step("Almost ready", self._build_downloads())
        line = QHBoxLayout(self)
        line.setContentsMargins(24, 24, 40, 24)
        line.setSpacing(40)
        line.addWidget(self.face, 4)
        line.addWidget(self.steps, 5)

    def _add_step(self, title: str, parts: list) -> QWidget:
        step = QWidget()
        lines = QVBoxLayout(step)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(16)
        heading = QLabel(title)
        heading.setObjectName("heading")
        lines.addStretch()
        lines.addWidget(heading)
        for part in parts:
            if isinstance(part, QWidget):
                lines.addWidget(part)
            else:
                lines.addLayout(part)
        lines.addStretch()
        self.steps.addWidget(step)
        return step

    @staticmethod
    def _row(*buttons) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        for button in buttons:
            row.addWidget(button)
        row.addStretch()
        return row

    def _build_name(self) -> list:
        self.name = QLineEdit(maxLength=settings.SETTINGS["username"].longest)
        self.name.returnPressed.connect(self._take_name)
        self.name.textEdited.connect(lambda _: self.name_note.say(""))
        self.name_note = Note()
        label = QLabel("What should I call you?")
        label.setBuddy(self.name)
        self.name.setAccessibleName("Your name")
        return [label, self.name, self.name_note, self._row(theme.button("Continue", self._take_name, "main"))]

    def _build_companion(self) -> list:
        self.avatars = Segments({name: avatar.title for name, avatar in AVATARS.items()})
        self.avatars.setAccessibleName("Companion")
        self.avatars.picked.connect(lambda name: self._save(avatar=name, gender=AVATARS[name].gender))
        self.about = QLabel(objectName="muted")
        self.persona = Field("persona", "Persona", PERSONAS)
        self.persona.saved.connect(self.saved)
        self.offer = AvatarOffer()
        self.offer.finished.connect(lambda: self.saved.emit(settings.load()))
        self.go_on = theme.button("Continue", self._meet, "main")
        self.offer.panel.buttons.insertWidget(1, theme.button("Use a ring instead", self._decline))
        self.companion_note = Note()
        return [self.avatars, self.about, self.persona, self.offer, self.companion_note, self._row(self.go_on)]

    def _build_downloads(self) -> list:
        why = QLabel("Markus thinks on this computer, not in the cloud. That needs these files once. You can pause at "
                     "any time, or close the window and continue later.", wordWrap=True)
        self.panel = DownloadPanel(lambda: missing_parts(vision=False))
        self.panel.finished.connect(self.go)
        return [why, self.panel]

    def apply(self, s: dict):
        self.face.apply(s)
        self.avatars.show_value(pick(s))
        self.about.setText(ABOUT[pick(s)])
        self.persona.show_value(s["persona"])
        self.offer.apply(s)
        self.go_on.setVisible(installed(pick(s)))

    def go(self):
        """To the first question that is still open."""
        if not settings.load()["username"]:
            self._show(self.name_step, self.name)
        elif not self._met:
            self._show(self.companion_step, self.avatars)
        elif missing():
            self.panel.refresh()
            self._show(self.download_step, self.panel.button)
        else:
            self.ready.emit()

    def _show(self, step: QWidget, first: QWidget):
        self.steps.setCurrentWidget(step)
        first.setFocus()

    def _take_name(self):
        if not self.name.text().strip():
            return self.name_note.say("Type a name first. Any name you like is fine.", problem=True)
        if self._save(username=self.name.text()):
            self.go()

    def _meet(self):
        self._met = True
        self.go()

    def _decline(self):
        if self._save(mode="ring"):
            self._meet()

    def _save(self, **changes) -> bool:
        note = self.name_note if "username" in changes else self.companion_note
        try:
            s = settings.update(**changes)
        except ValueError as problem:
            note.say(str(problem).replace("username", "The name"), problem=True)
        except OSError as problem:
            note.say(not_saved(problem), problem=True)
        else:
            note.say("")
            self.saved.emit(s)
            return True
        return False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.face.setFixedHeight(min(self.height() - 48, (self.width() - 104) * 4 // 9))  # in the middle, not below

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self.go)  # the settings may have answered a question meanwhile

    def hideEvent(self, event):
        super().hideEvent(event)
        self.face.portrait.close_avatar()
