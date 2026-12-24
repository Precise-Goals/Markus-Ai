"""Settings shared by the window and the terminal, kept in one JSON file."""

import copy
import json
import msvcrt
import os
import time
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any, NamedTuple

DATA_ROOT = Path(os.getenv("MARKUS_DATA") or Path(os.getenv("LOCALAPPDATA") or Path.home()) / "Markus")
SETTINGS_FILE = DATA_ROOT / "settings.json"


class Setting(NamedTuple):
    default: Any
    help: str
    choices: tuple = ()
    longest: int = 0  # characters, for a text, each text in a list or each name in a table
    most: int = 0  # entries in a list or table
    folder: bool = False


SETTINGS = {
    "username": Setting("", "Your name", longest=40),
    "ai_name": Setting("Markus", "The assistant's name", longest=30),
    "gender": Setting("female", "The assistant's gender", choices=("female", "male", "neutral")),
    "avatar": Setting("auto", "The assistant's face. auto picks one that fits the gender",
                      choices=("auto", "haru", "mao", "ren", "wanko")),
    "ascii_color": Setting("full", "Colors of the face made of characters", choices=("full", "mono", "none")),
    "persona": Setting("partner", "How the assistant behaves",
                       choices=("partner", "cheerful", "calm", "professional", "witty")),
    "persona_notes": Setting("", "Extra wishes for the persona, in your own words", longest=300),
    "voice": Setting("auto", "The assistant's voice. auto follows the gender",
                     choices=("auto", "ava-female", "emma-female", "neerja-female-indian", "swara-female-hindi",
                              "andrew-male", "brian-male", "guy-male", "prabhat-male-indian",
                              "madhur-male-hindi")),
    "voice_engine": Setting("online", "Where the voice is made. online sounds natural, but sends every spoken "
                                      "sentence to Microsoft. offline uses a Windows voice and sends nothing",
                            choices=("online", "offline")),
    "memory": Setting(True, "Remember past conversations"),
    "facts": Setting([], "What the assistant always remembers about you", longest=160, most=20),
    "theme": Setting("dark", "Window colors", choices=("dark", "light")),
    "mode": Setting("avatar", "What the window shows: the talking avatar, the avatar drawn with characters, or a ring "
                              "that moves with the sound", choices=("avatar", "ascii", "ring")),
    "motion": Setting("full", "How much moves. reduced keeps the avatar still, except for the mouth and the expression",
                      choices=("full", "reduced")),
    "chat_model": Setting("", "Model for talking. Empty picks the standard one", longest=200),
    "vision_model": Setting("", "Model for looking at the screen. Empty picks one that can see", longest=200),
    "model_files": Setting([], "Your own GGUF files outside the models folder", longest=260, most=30),
    "context": Setting(4096, "How much text the model can see at once, in tokens", choices=(2048, 4096, 8192)),
    "custom_apps": Setting({}, "Apps you added yourself, each with its file", longest=60, most=100),
    "blocked_apps": Setting([], "Apps the assistant must not open", longest=200, most=200),
    "models_dir": Setting("", "Folder for AI models. Empty uses the standard place", folder=True),
}

KINDS = {str: "text", bool: "on or off", int: "a whole number", list: "a list", dict: "a table"}


def is_app_file(path: str) -> bool:
    return os.path.isabs(path) and path.lower().endswith((".exe", ".lnk"))


def check(key: str, value: Any) -> Any:
    """Return the value ready to save, or raise ValueError with a readable reason."""
    if key not in SETTINGS:
        raise ValueError(f"There is no setting called {key}.")
    rule = SETTINGS[key]
    if type(value) is not type(rule.default):
        raise ValueError(f"{key} must be {KINDS[type(rule.default)]}.")
    if rule.folder:
        value = value.strip().strip('"')  # Windows copies a path with quotes
        if value and not (os.path.isabs(value) and os.path.isdir(value)):
            raise ValueError(f"{key} must be the full path of a folder that exists.")
    elif isinstance(value, str):
        value = " ".join(value.split())
    elif isinstance(value, list):
        if not all(isinstance(entry, str) for entry in value):
            raise ValueError(f"{key} must be a list of texts.")
        # One line each: a line break could pass for a new rule in the model's instructions.
        value = [line for entry in value if (line := " ".join(entry.splitlines()).strip())]
    if rule.choices and value not in rule.choices:
        raise ValueError(f"{key} must be one of: {', '.join(map(str, rule.choices))}.")
    if key == "ai_name" and not value:
        raise ValueError("ai_name cannot be empty.")
    if key == "custom_apps" and not all(isinstance(path, str) and is_app_file(path) for path in value.values()):
        raise ValueError("custom_apps must hold full paths of .exe or .lnk files.")
    texts = value if isinstance(value, (list, dict)) else [value]
    if rule.longest and any(not isinstance(t, str) or len(t) > rule.longest for t in texts):
        raise ValueError(f"{key} can be at most {rule.longest} characters long.")
    if rule.most and len(value) > rule.most:
        raise ValueError(f"{key} can hold at most {rule.most} entries.")
    return value


def _read() -> dict:
    """What the file holds. Raises ValueError when it is damaged."""
    try:
        saved = json.loads(_patiently(lambda: SETTINGS_FILE.read_text("utf-8-sig")))
    except FileNotFoundError:
        return {}
    if not isinstance(saved, dict):
        raise ValueError("it is not a table of settings")
    return saved


def problem() -> str:
    """One sentence when an edit by hand went wrong, else nothing."""
    try:
        saved = _read()
    except ValueError as e:
        return f"The standard settings are used, because {SETTINGS_FILE} is damaged: {e}."
    wrong = []
    for key in SETTINGS.keys() & saved.keys():
        try:
            check(key, saved[key])
        except ValueError as e:
            wrong.append(str(e))
    return f"Not everything in {SETTINGS_FILE} can be used. {' '.join(sorted(wrong))}" if wrong else ""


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
    try:
        saved = _read()
    except ValueError:  # maybe an editor is saving it right now, so the file is left alone
        saved = {}
    return {key: _usable(key, saved.get(key)) for key in SETTINGS}


def _usable(key: str, value: Any) -> Any:
    with suppress(ValueError):
        return check(key, value)
    good = copy.deepcopy(SETTINGS[key].default)
    if type(value) is type(good) is list:  # one bad entry must not take the others with it
        for entry in value:
            with suppress(ValueError):
                good = check(key, [*good, entry])
    elif type(value) is type(good) is dict:
        for name, entry in value.items():
            with suppress(ValueError):
                good = check(key, {**good, name: entry})
    return good


def update(**changes) -> dict:
    """Save only these settings. The file is read again first, so the window and
    the terminal do not undo each other's changes."""
    checked = {key: check(key, value) for key, value in changes.items()}
    with alone("settings"):
        try:
            saved = _read()
        except ValueError:
            _patiently(lambda: os.replace(SETTINGS_FILE, SETTINGS_FILE.with_suffix(".json.bad")))
            saved = {}
        _write({**saved, **checked})
    return load()


def parse(key: str, text: str) -> Any:
    """Turn what someone typed into a value for this setting."""
    kind = type(SETTINGS[key].default) if key in SETTINGS else str
    if kind is bool:
        answers = {"on": True, "yes": True, "true": True, "off": False, "no": False, "false": False}
        text = answers.get(text.strip().lower(), text)
    elif kind is int:
        try:
            text = int(text)
        except ValueError:
            pass  # check() explains what is allowed
    return check(key, text)
