"""Settings shared by the window and the terminal, kept in one JSON file."""

import copy
import json
import msvcrt
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, NamedTuple

DATA_ROOT = Path(os.getenv("MARKUS_DATA") or Path(os.getenv("LOCALAPPDATA") or Path.home()) / "Markus")
SETTINGS_FILE = DATA_ROOT / "settings.json"


class Setting(NamedTuple):
    default: Any
    help: str
    choices: tuple = ()
    longest: int = 0  # characters, for a text or each text in a list
    most: int = 0  # entries in a list


SETTINGS = {
    "theme": Setting("dark", "Window colors", choices=("dark", "light")),
}

KINDS = {str: "text", bool: "on or off", int: "a whole number", list: "a list", dict: "a table"}


def check(key: str, value: Any) -> Any:
    """Return the value ready to save, or raise ValueError with a readable reason."""
    if key not in SETTINGS:
        raise ValueError(f"There is no setting called {key}.")
    rule = SETTINGS[key]
    if type(value) is not type(rule.default):
        raise ValueError(f"{key} must be {KINDS[type(rule.default)]}.")
    if isinstance(value, str):
        value = " ".join(value.split())
    if rule.choices and value not in rule.choices:
        raise ValueError(f"{key} must be one of: {', '.join(map(str, rule.choices))}.")
    texts = value if isinstance(value, list) else [value]
    if rule.longest and any(not isinstance(t, str) or len(t) > rule.longest for t in texts):
        raise ValueError(f"{key} can be at most {rule.longest} characters long.")
    if rule.most and len(value) > rule.most:
        raise ValueError(f"{key} can hold at most {rule.most} entries.")
    return value


def _read() -> dict:
    try:
        return json.loads(_patiently(lambda: SETTINGS_FILE.read_text("utf-8")))
    except FileNotFoundError:
        return {}


def _patiently(action):
    """Windows blocks a file for a moment while the other program uses it."""
    for _ in range(40):
        try:
            return action()
        except PermissionError:
            time.sleep(0.025)
    return action()


@contextmanager
def alone(name: str):
    """Only one thread of one program at a time gets in. Windows opens the lock when a program ends."""
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    with open(DATA_ROOT / f"{name}.lock", "a") as file:
        while True:
            try:
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                time.sleep(0.02)
        try:
            yield
        finally:
            msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)


def _write(saved: dict):
    new = SETTINGS_FILE.with_suffix(".tmp")
    try:
        new.write_text(json.dumps(saved, indent=2, ensure_ascii=False), "utf-8")
        _patiently(lambda: os.replace(new, SETTINGS_FILE))
    except OSError:
        new.unlink(missing_ok=True)
        raise


def load() -> dict:
    """Every setting: what the user chose, or its default when that is not valid."""
    saved, result = _read(), {}
    for key, rule in SETTINGS.items():
        try:
            result[key] = check(key, saved[key])
        except (KeyError, ValueError):
            result[key] = copy.deepcopy(rule.default)
    return result


def update(**changes) -> dict:
    """Save only these settings. The file is read again first, so the window and
    the terminal do not undo each other's changes."""
    checked = {key: check(key, value) for key, value in changes.items()}
    with alone("settings"):
        _write({**_read(), **checked})
    return load()
