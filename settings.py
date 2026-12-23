"""Settings shared by the window and the terminal, kept in one JSON file."""

import copy
import json
import os
from pathlib import Path
from typing import Any, NamedTuple

DATA_ROOT = Path(os.getenv("MARKUS_DATA") or Path(os.getenv("LOCALAPPDATA") or Path.home()) / "Markus")
SETTINGS_FILE = DATA_ROOT / "settings.json"


class Setting(NamedTuple):
    default: Any
    help: str


SETTINGS = {
    "theme": Setting("dark", "Window colors"),
}


def _read() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text("utf-8"))
    except FileNotFoundError:
        return {}


def _write(saved: dict):
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(saved, indent=2, ensure_ascii=False), "utf-8")


def load() -> dict:
    """Every setting: what the user chose, or its default."""
    return {**{key: copy.deepcopy(rule.default) for key, rule in SETTINGS.items()}, **_read()}


def update(**changes) -> dict:
    """Save only these settings. The file is read again first, so the window and
    the terminal do not undo each other's changes."""
    _write({**_read(), **changes})
    return load()
