"""What went wrong, above the page."""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel

from ui import theme


class Notices(QFrame):
    """The newest problem as readable text. It stays until the user dismisses it, or it is solved."""

    def __init__(self):
        super().__init__(objectName="notice")
        self._open, self._known = {}, {}  # what it is about: the sentence
        self.text = QLabel(wordWrap=True, textFormat=Qt.TextFormat.PlainText)
        self.text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.more = QLabel(objectName="muted")
        line = QHBoxLayout(self)
        line.setContentsMargins(16, 8, 8, 8)
        line.setSpacing(16)
        line.addWidget(self.text, 1)
        line.addWidget(self.more)
        line.addWidget(theme.button("Dismiss", self.dismiss))
        self._show()

    def report(self, problem: str):
        """Something that just happened."""
        self._open.pop(problem, None)  # so that it becomes the newest
        self._open[problem] = problem
        self._show()

    def check(self, about: str, problem: str):
        """The state of something: "" when it is fine. A dismissed problem only comes back when it changes."""
        if problem == self._known.get(about, ""):
            return
        self._known[about] = problem
        self._open.pop(about, None)
        if problem:
            self._open[about] = problem
        self._show()

    def dismiss(self):
        self._open.popitem()
        self._show()

    def _show(self):
        newest = next(reversed(self._open.values()), "")
        self.text.setText(newest)
        self.more.setText(f"{len(self._open) - 1} more")
        self.more.setVisible(len(self._open) > 1)
        self.setVisible(bool(newest))
