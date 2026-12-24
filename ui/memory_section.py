"""What the assistant remembers, in the settings."""

import re

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

import settings
from config import older_copies
from features.persona import remember
from ui import theme
from ui.fields import Note
from ui.job import Job
from ui.section import Section

SHOWN = 10  # past conversations


class Facts(QWidget):
    """The facts as lines that can be changed, removed and added."""

    saved = pyqtSignal(dict)

    def __init__(self):
        super().__init__()
        self._facts = None
        self.rows = QVBoxLayout()
        self.rows.setSpacing(8)
        self.new = QLineEdit(maxLength=settings.SETTINGS["facts"].longest, placeholderText="For example: my exam is in March")
        self.new.setAccessibleName("New fact about you")
        self.new.returnPressed.connect(self._add)
        self.new.textEdited.connect(lambda _: self.note.say(""))
        self.note = Note()
        lines = QVBoxLayout(self)
        lines.setContentsMargins(0, 0, 0, 0)
        lines.setSpacing(8)
        lines.addLayout(self.rows)
        lines.addLayout(self._line(self.new, theme.button("Add fact", self._add)))
        lines.addWidget(self.note)

    @staticmethod
    def _line(*widgets) -> QHBoxLayout:
        line = QHBoxLayout()
        line.setSpacing(8)
        for widget in widgets:
            line.addWidget(widget)
        return line

    def show_facts(self, facts: list):
        if facts == self._facts or any(edit.hasFocus() and edit.isModified() for edit in self.edits()):
            return
        self._facts = facts
        while self.rows.count():
            self.rows.takeAt(0).widget().deleteLater()
        for number, fact in enumerate(facts, 1):
            edit = QLineEdit(fact, maxLength=self.new.maxLength())
            edit.setAccessibleName(f"Fact {number}")
            edit.setCursorPosition(0)
            edit.editingFinished.connect(lambda edit=edit, fact=fact: self._change(fact, edit.text()))
            remove = theme.button("Remove", lambda fact=fact: self._change(fact, ""))
            remove.setAccessibleName(f"Remove fact {number}")
            row = QWidget()
            row.setLayout(self._line(edit, remove))
            row.layout().setContentsMargins(0, 0, 0, 0)
            self.rows.addWidget(row)

    def edits(self) -> list:
        return [self.rows.itemAt(i).widget().findChild(QLineEdit) for i in range(self.rows.count())]

    def _change(self, old: str, new: str):
        if new == old:
            return
        # The terminal may have changed the list meanwhile, so only this one fact is replaced.
        known = settings.load()["facts"]
        self._save(lambda: settings.update(facts=[line for fact in known if (line := new if fact == old else fact)]))

    def _add(self):
        if self.new.text().strip():
            self._save(lambda: remember(self.new.text()) and self.new.clear())
        else:
            self.note.say("Type something about you first", problem=True)
        self.new.setFocus()

    def _save(self, action):
        self.note.say("")
        try:
            action()
        except ValueError as problem:
            self.note.say(str(problem).replace("facts", "This list"), problem=True)
        except OSError as problem:
            self.note.say(f"This could not be saved ({problem.strerror}). Close other programs that use "
                          f"{settings.DATA_ROOT}, then try again.", problem=True)
        else:
            self.saved.emit(settings.load())


class Memory(Section):
    name = "Memory"

    def build(self):
        self.add_field("memory", "Remember past conversations",
                       "They are stored only on this computer, and help to answer later questions")
        self.facts = Facts()
        self.facts.saved.connect(self.saved)
        self.add_group("Always remember about you", self.facts)

        self.recent = QLabel(wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        self.recent.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.erase = theme.button("Erase past conversations", self._ask, "danger")
        self.question = QWidget()
        self.what = QLabel(wordWrap=True)
        self.really = theme.button("Erase conversations", self._erase, "danger")
        self.keep = theme.button("Keep conversations", self._keep)
        answers = QHBoxLayout()
        answers.setSpacing(8)
        answers.addWidget(self.keep)
        answers.addWidget(self.really)
        answers.addStretch()
        ask = QVBoxLayout(self.question)
        ask.setContentsMargins(0, 16, 0, 0)
        ask.setSpacing(16)
        ask.addWidget(self.what)
        ask.addLayout(answers)
        self.add_group("Recent conversations", self.recent, self.question, self.erase)
        self.question.hide()

    def apply(self, s: dict):
        super().apply(s)
        self.facts.show_facts(s["facts"])

    def opened(self):
        self.erase.hide()
        self.recent.setText("Reading past conversations...")
        self._read()

    def _read(self):
        def read():
            vault = self.core.vault()
            return vault.problem, vault.count(), vault.recent(SHOWN)

        Job(self, read, self._show, self._show_problem)

    def _show(self, found: tuple):
        problem, self._count, recent = found
        self.recent.setText(problem or "\n\n".join(map(readable, recent)) or "There are no past conversations yet.")
        self.erase.setVisible(bool(self._count))

    def _show_problem(self, problem: str):
        self.recent.setText(f"Past conversations cannot be read now ({problem}). Close other programs that use "
                            f"{settings.DATA_ROOT}, then open this page again.")

    def _ask(self):
        self.what.setText(f"Erase all {self._count} past conversations? This cannot be undone. "
                          f"The facts above stay.{older()}")
        self.erase.hide()
        self.question.show()
        self.keep.setFocus()
        QTimer.singleShot(0, lambda: self.ensureWidgetVisible(self.question))

    def _keep(self):
        self.question.hide()
        self.erase.show()
        self.erase.setFocus()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape and self.question.isVisible():
            self._keep()
        else:
            super().keyPressEvent(event)

    def _erase(self):
        self.question.hide()
        self.recent.setText("Erasing...")
        self.setFocus()
        Job(self, self.core.erase, lambda _: self.recent.setText(f"All past conversations are erased.{older()}"),
            self._show_problem)


def older() -> str:
    """Names what erasing does not touch."""
    copies = older_copies()
    return ("\n\nAn older version of Markus kept its own copy. It is not erased. Delete it yourself if you do not "
            f"need it:\n{chr(10).join(map(theme.breakable, copies))}") if copies else ""


def readable(stored: str) -> str:
    """One stored exchange as two lines, without the words that are there for the model."""
    match = re.fullmatch(r"(\S+ \d+:\d+):\d+\s+User inquired: '(.*)'\. Markus answered: '(.*)'", stored, re.S)
    return f"{match[1]}\n{match[2]}\n{match[3]}" if match else stored
