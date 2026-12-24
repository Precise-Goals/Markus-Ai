"""The apps the assistant can open, in the settings."""

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

import settings
from features import apps
from ui import theme
from ui.fields import Note
from ui.job import Job
from ui.section import Section


class Apps(Section):
    name = "Apps"

    def build(self):
        self._apps = []
        self.search = QLineEdit(placeholderText="Type a part of the name", clearButtonEnabled=True)
        self.search.setAccessibleName("Find an app")
        self.search.textChanged.connect(self._show)
        self.list = QListWidget(objectName="framed")
        self.list.setAccessibleName("Apps")
        self.list.setMinimumHeight(200)
        self.list.currentItemChanged.connect(self._show_actions)
        self.list.itemActivated.connect(lambda _: self._open())
        self.open = theme.button("Open app", self._open)
        self.block = theme.button("Block app", self._block)
        self.remove = theme.button("Remove from list", self._remove)
        self.actions = self._row(self.open, self.block, self.remove)
        self.note = Note()
        self.add_group("Find an app", self.search, self.list, self.actions, self.note)
        self.lines.setStretch(self.lines.count() - 1, 1)

        self.new_name = QLineEdit(maxLength=settings.SETTINGS["custom_apps"].longest)
        self.new_name.setAccessibleName("Name to say")
        self.new_name.returnPressed.connect(self._add)
        self.form = QWidget()
        lines = QVBoxLayout(self.form)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(8)
        self.file = QLabel(wordWrap=True)
        for part in (self.file, QLabel("Name to say"), self.new_name,
                     self._row(theme.button("Add app", self._add, "main"), theme.button("Cancel", self._cancel))):
            lines.addWidget(part)
        self.browse = theme.button("Choose a file", self._browse)
        self.add_group("Add an app that is not listed", self.form, self.browse)
        self.form.hide()
        self._show_actions()

    @staticmethod
    def _row(*buttons) -> QWidget:
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        for button in buttons:
            line.addWidget(button)
        line.addStretch()
        return row

    def opened(self):
        if not self._apps:
            self.note.say("Reading the list of apps...")
        self._read()

    def apply(self, s: dict):
        super().apply(s)
        self._blocked = {name.casefold() for name in s["blocked_apps"]}
        if self._apps:
            self._read()  # added and removed apps are part of the list

    def _read(self):
        Job(self, apps.list_apps, self._take, lambda problem: self.note.say(problem, problem=True))

    def _take(self, found: list):
        if not self._apps:
            self.note.say("")
        self._apps = found
        self._show()

    def _show(self):
        chosen = self._chosen()
        wanted = self.search.text().strip().casefold()
        self.list.clear()
        for app in self._apps:
            if wanted in app.name.casefold():
                blocked, added = app.name.casefold() in self._blocked, " (added by you)" if app.custom else ""
                item = QListWidgetItem(app.name + (" (blocked)" if blocked else added))
                item.setData(Qt.ItemDataRole.UserRole, app)
                self.list.addItem(item)
                if chosen and app.name == chosen.name:
                    self.list.setCurrentItem(item)
        if self._apps and not self.list.count():
            self.list.addItem(QListWidgetItem("No app has this in its name"))
            self.list.item(0).setFlags(Qt.ItemFlag.NoItemFlags)
        self._show_actions()

    def _chosen(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _show_actions(self):
        app = self._chosen()
        self.actions.setVisible(bool(app))
        if app:
            self.block.setText("Allow app" if app.name.casefold() in self._blocked else "Block app")
            self.remove.setVisible(app.custom)

    def _open(self):
        name = self._chosen().name
        self._do(lambda: apps.open_app(name))

    def _block(self):
        name = self._chosen().name
        if name.casefold() in self._blocked:
            self._do(lambda: f"{apps.allow(name)} may be opened again.")
        else:
            self._do(lambda: f"{apps.block(name)} will not be opened any more.")

    def _remove(self):
        name = self._chosen().name
        self._do(lambda: apps.remove_app(name) or f"Removed {name} from the list. The file is still there.")

    def _do(self, action):
        def done(sentence: str):
            self.note.say(sentence)
            self.saved.emit(settings.load())

        Job(self, action, done, lambda problem: self.note.say(problem, problem=True))

    def _browse(self):
        # Without the option, Windows would return what a shortcut points to and lose its arguments.
        path, _ = QFileDialog.getOpenFileName(self, "Add an app", "", "Apps (*.exe *.lnk)",
                                              options=QFileDialog.Option.DontResolveSymlinks)
        if path:
            self._file = str(Path(path))
            self.file.setText(theme.breakable(self._file))
            self.new_name.setText(Path(path).stem)
            self.browse.hide()
            self.form.show()
            self.new_name.setFocus()
            self.new_name.selectAll()

    def _add(self):
        name, path = self.new_name.text(), self._file

        def add():
            apps.add_app(name, path)
            return f"Added {name}. Say: open {name}"

        self._cancel()
        self._do(add)

    def _cancel(self):
        self.form.hide()
        self.browse.show()
