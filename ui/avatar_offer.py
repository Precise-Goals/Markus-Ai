"""Downloads the chosen avatar, once the user has accepted the terms of its maker."""

import re
from functools import partial

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QLabel, QVBoxLayout, QWidget

from features.avatar import AVATARS, NOTICE, TERMS, download, installed, pick
from ui import theme
from ui.downloads import DownloadPanel, Part


class AvatarOffer(QWidget):
    """Only visible while the chosen avatar is not on this computer."""

    finished = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._name = "haru"
        self.terms = QLabel(objectName="muted", wordWrap=True, openExternalLinks=True)
        self.terms.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        self.panel = DownloadPanel(self._parts, "Accept and download")
        self.panel.what.hide()  # the user has just chosen it
        self.panel.finished.connect(self.finished)
        lines = QVBoxLayout(self)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(12)
        lines.addWidget(self.terms)
        lines.addWidget(self.panel)

    def apply(self, s: dict):
        self._name = pick(s)
        link = rf'<a style="color: {theme.colors(s)["accent"]}" href="\1">live2d.com</a>'
        self.terms.setText(re.sub(r"(https://\S+)", link, TERMS) + ". " + NOTICE)
        self.panel.refresh()
        self.setHidden(installed(self._name))

    def _parts(self) -> list[Part]:
        avatar = AVATARS[self._name]
        return [] if installed(self._name) else [Part(avatar.title, avatar.size, partial(download, self._name))]
