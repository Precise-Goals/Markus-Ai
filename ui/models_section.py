"""The AI models, in the settings."""

from functools import partial

from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QWidget

import settings
from config import MODELS_DIR
from Core.downloads import DownloadError, add_model, install, missing
from Core.llama_server import find_models
from ui import theme
from ui.downloads import DownloadPanel, Part
from ui.fields import Choice, Note, not_saved
from ui.section import Section


def missing_parts(vision: bool = True) -> list[Part]:
    return [Part(part.title, part.size, partial(install, part)) for part in missing(vision)]


class Models(Section):
    name = "Models"

    def build(self):
        self.chat = self.add_field("chat_model", "Talks with you", "", control=Choice({}))
        self.vision = self.add_field("vision_model", "Looks at the screen", "Only models with eyes are listed: those "
                                     "with an mmproj file beside them", control=Choice({}))
        self.note = Note()
        self.add_group("Your own model", theme.button("Add a GGUF file", self._add), self.note)
        self.panel = DownloadPanel(missing_parts)
        self.panel.finished.connect(self.opened)
        self.add_group("Still to download", self.panel)
        self.add_field("context", "Length of the conversation",
                       "How much text the model can see at once, in tokens. More needs more graphics memory")

        self.folder, self.folder_note = QLabel(wordWrap=True), Note()
        self.standard = theme.button("Use the standard folder", lambda: self._use_folder(""))
        buttons = QWidget()
        line = QHBoxLayout(buttons)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(theme.button("Choose a folder", self._choose_folder))
        line.addWidget(self.standard)
        line.addStretch()
        self.add_group("Folder for models", self.folder, buttons, self.folder_note)

    def apply(self, s: dict):
        self._list_models()
        super().apply(s)
        self.folder.setText(theme.breakable(s["models_dir"] or MODELS_DIR))
        self.standard.setVisible(bool(s["models_dir"]))

    def opened(self):
        self._list_models()
        self.panel.refresh()

    def _list_models(self):
        models, s = find_models(), settings.load()
        for field, able in ((self.chat, list(models)), (self.vision, [name for name in models if models[name].mmproj])):
            chosen = s[field.key]
            lost = {chosen: f"{chosen} (moved or deleted)"} if chosen and chosen not in able else {}
            field.control.set_choices({"": "Standard", **{name: name for name in able}, **lost})
            field.control.show_value(chosen)

    def _add(self):
        path, _ = QFileDialog.getOpenFileName(self, "Add a model", "", "AI models (*.gguf)")
        if not path:
            return
        try:
            name = add_model(path)
        except DownloadError as problem:
            return self.note.say(str(problem), problem=True)
        self.note.say(f"Added {name}. You can choose it above.")
        self.saved.emit(settings.load())

    def _choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Folder for models", settings.load()["models_dir"] or MODELS_DIR)
        if folder:
            self._use_folder(folder)

    def _use_folder(self, folder: str):
        try:
            s = settings.update(models_dir=folder)
        except ValueError as problem:
            return self.folder_note.say(str(problem).replace("models_dir", "The folder for models"), problem=True)
        except OSError as problem:
            return self.folder_note.say(not_saved(problem), problem=True)
        self.folder_note.say("Restart Markus to use this folder. Models in the old one stay where they are.")
        self.saved.emit(s)
