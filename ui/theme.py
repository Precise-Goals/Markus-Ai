"""Colors, fonts and the one style sheet of the window."""

import glob
import os

from PyQt6.QtGui import QFont, QFontDatabase
from PyQt6.QtWidgets import QPushButton

from config import FONTS_DIR

# Text on "back" and "panel" has a contrast of at least 4.5 to 1, and "edge" around a control at least 3 to 1.
DARK = dict(back="#000000", panel="#1C1C1E", line="#2C2C2E", edge="#6E6E73", text="#F5F5F7", muted="#A1A1A6",
            accent="#00F5D4", chosen="#0B3B36", danger="#FF7A70")
LIGHT = dict(back="#F5F5F7", panel="#FFFFFF", line="#DEDEE3", edge="#86868B", text="#1D1D1F", muted="#5F5F64",
             accent="#007083", chosen="#D3ECEF", danger="#B3261E")


def colors(s: dict) -> dict:
    return DARK if s["theme"] == "dark" else LIGHT


def font() -> QFont:
    """Poppins, which ships with Markus, and the Windows font for the scripts it lacks."""
    for path in glob.glob(os.path.join(FONTS_DIR, "*.ttf")):
        QFontDatabase.addApplicationFont(path)
    chosen = QFont(["Poppins", "Nirmala UI", "Segoe UI"])
    chosen.setPixelSize(14)
    return chosen


def console_font() -> QFont:
    """For the text beside the face made of characters."""
    chosen = QFont(["Consolas", "Nirmala UI"])
    chosen.setPixelSize(14)
    return chosen


def button(text: str, on_click, kind: str = "") -> QPushButton:
    """kind is "main" for the one action a view is about, "danger", or "" for all others."""
    made = QPushButton(text)
    made.setObjectName(kind)
    made.setAutoDefault(False)
    made.clicked.connect(lambda: on_click())
    return made


def style_sheet(c: dict) -> str:
    return f"""
    QWidget {{ background: {c['back']}; color: {c['text']}; }}
    QLabel {{ background: transparent; }}
    QLabel#muted, QLabel#status, QLabel#clock {{ color: {c['muted']}; }}
    QLabel#clock {{ font-size: 16px; }}
    QLabel#title {{ font-size: 32px; font-weight: 300; }}
    QLabel#problem {{ color: {c['danger']}; }}

    QPushButton {{ background: {c['panel']}; border: 2px solid {c['line']}; border-radius: 18px;
                   padding: 6px 16px; font-weight: 500; }}
    QPushButton:hover {{ border-color: {c['edge']}; }}
    QPushButton:pressed {{ background: {c['line']}; }}
    QPushButton:focus {{ border-color: {c['accent']}; }}
    QPushButton#main {{ background: {c['text']}; color: {c['back']}; border-color: {c['text']}; }}
    QPushButton#main:hover {{ background: {c['muted']}; border-color: {c['muted']}; }}
    QPushButton#main:focus {{ border-color: {c['accent']}; }}
    QPushButton#danger {{ color: {c['danger']}; }}

    QLineEdit {{ background: {c['panel']}; border: 1px solid {c['edge']}; border-radius: 10px; padding: 9px 13px;
                 selection-background-color: {c['accent']}; selection-color: {c['back']}; }}
    QLineEdit:focus {{ border: 2px solid {c['accent']}; padding: 8px 12px; }}

    QTextEdit {{ border: 2px solid transparent; border-radius: 10px;
                 selection-background-color: {c['accent']}; selection-color: {c['back']}; }}
    QTextEdit:focus {{ border-color: {c['line']}; }}

    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
    QScrollBar::handle:vertical {{ background: {c['edge']}; border-radius: 3px; min-height: 32px; margin: 0 2px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QToolTip {{ background: {c['panel']}; color: {c['text']}; border: 1px solid {c['edge']}; padding: 4px 8px; }}
    """
