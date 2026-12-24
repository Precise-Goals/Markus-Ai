"""Finds and opens the apps of this computer. Only known apps, never a path or a command."""

import ctypes
import json
import os
import re
import subprocess
import unicodedata
from typing import NamedTuple

import settings

# With the full path, so a file of the same name in the current folder is never used.
WINDOWS = os.environ.get("SystemRoot", r"C:\Windows")
EXPLORER = WINDOWS + r"\explorer.exe"
POWERSHELL = WINDOWS + r"\System32\WindowsPowerShell\v1.0\powershell.exe"
LIST_COMMAND = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; ConvertTo-Json @(Get-StartApps)"

PROGRAMS = (".exe", ".msc", ".bat", ".cmd", ".lnk")


def _words(text: str) -> list:
    """The words of a name, without capitals, accents and signs: Notepad++ is notepad plus plus."""
    text = unicodedata.normalize("NFKD", re.sub("[™®©]", " ", text)).casefold()
    text = re.sub("[\u0300-\u036f'’\u200b-\u200d]", "", text).replace("+", " plus ").replace("&", " and ")
    return "".join(c if c.isalnum() or unicodedata.category(c)[0] == "M" else " " for c in text).split()


# Words people say around a name. The second group is only left out when the first was not enough.
AROUND = set(_words(
    "the a an my me it this that please open launch start run up for "
    "kholo khol kholna kholiye chalao chala chalana chalu shuru karo kar karna kardo do de dena zara ko mujhe mera meri "
    "खोलो खोल खोलना खोलिए चलाओ चला चलाना चालू शुरू करो कर करना दो दे ज़रा को मुझे मेरा मेरी"
))
KINDS = set(_words("app application program software browser microsoft ms window windows ऐप एप माइक्रोसॉफ्ट ब्राउज़र"))
MAKERS = {"microsoft", "windows", "google", "adobe"}  # often left out: "chrome", "photoshop"
HELPERS = {"help", "manual", "manuals", "documentation", "website", "support", "readme", "preferences", "reset",
           "installer", "uninstaller", "updater", "troubleshooter"}


class AppError(ValueError):
    """Nothing was opened or changed. The message is one plain sentence for the user."""


class App(NamedTuple):
    name: str
    target: str  # what Windows calls it: an app id, or the path of a file the user added
    custom: bool = False


_start_apps = None  # reading the Start menu takes about 1.5 seconds


def list_apps(refresh: bool = False) -> list:
    """Every app that can be opened, by name."""
    global _start_apps
    added = {"".join(_words(name)): App(name, path, custom=True)
             for name, path in settings.load()["custom_apps"].items()}
    if refresh or _start_apps is None or not (_start_apps or added):
        try:
            _start_apps = _read_start_menu()
        except AppError:
            _start_apps = _start_apps or []
            if not (_start_apps or added):
                raise
    others = [app for app in _start_apps if "".join(_words(app.name)) not in added]
    return sorted([*added.values(), *others], key=lambda app: app.name.casefold())


def _read_start_menu() -> list:
    try:
        reply = subprocess.run(
            [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", LIST_COMMAND],
            capture_output=True, stdin=subprocess.DEVNULL, timeout=20, check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).stdout
        found = [App(entry["Name"].strip(), entry["AppID"]) for entry in json.loads(reply.decode("utf-8-sig"))]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError):
        found = []
    apps = {}
    for app in found:
        if _can_be_opened(app):
            apps.setdefault(app.name.casefold(), app)
    if not apps:
        raise AppError("Windows did not give me its list of apps. Please try again in a moment.")
    return list(apps.values())


def _can_be_opened(app: App) -> bool:
    """The Start menu also holds web links, help files and uninstallers."""
    target = app.target.lower()
    if re.match(r"(https?|file):", target) or re.search(r"\buninstall\b", app.name, re.I):
        return False
    is_file = re.match(r"([a-z]:|\{[0-9a-f-]+\}|\\)\\", target)
    return not is_file or target.endswith(PROGRAMS) and not re.search(r"\\unins[^\\]*$", target)


def find(name: str) -> list:
    """The apps someone may mean by this name: one, several, or none when nothing is close enough."""
    return _match(name, list_apps())


def _match(name: str, known: list) -> list:
    exact = [app for app in known if app.name.casefold() == name.strip().casefold()]
    whole = _words(name)
    short = [word for word in whole if word not in AROUND]
    bare = [word for word in short if word not in KINDS]
    if exact or not bare or re.search(r"[\\/]|^\s*\w:", name):  # nothing but filler, or a path, is no name
        return exact
    if bare in (["computer"], ["pc"]):  # "my computer" and "this pc" are places that File Explorer shows
        return [app for app in known if app.target == "Microsoft.Windows.Explorer"]
    known = [app for app in known if _words(app.name)]  # a name made of signs cannot be spoken
    said = [whole, short, bare]
    for levels in ((_is_name, _is_program, _has_words), (_is_short_form, _is_misheard, _start_is_misheard)):
        for spoken in said:
            for matches in levels:
                found = [app for app in known if matches(spoken, app)
                         and not HELPERS.intersection(_words(app.name)).difference(spoken)]
                if found:
                    return found
    return []


def _is_name(spoken: list, app: App) -> bool:
    return "".join(spoken) in {"".join(words) for words in _with_and_without_maker(_words(app.name))}


def _is_program(spoken: list, app: App) -> bool:
    """The file name of the program: cmd is Command Prompt."""
    file = re.search(r"([^\\.]+)\.exe(\.\d+)?$", app.target, re.I)
    return bool(file) and "".join(spoken) == "".join(_words(file[1]))


def _has_words(spoken: list, app: App) -> bool:
    words = _words(app.name)
    neighbours = {"".join(words[i:j]) for i in range(len(words)) for j in range(i + 1, len(words) + 1)}
    return set(spoken) <= set(words) or "".join(spoken) in neighbours  # "power shell", "note pad"


def _is_short_form(spoken: list, app: App) -> bool:
    """vs code, vscode and vsc for Visual Studio Code, ppt for PowerPoint, calc for Calculator."""
    said = "".join(spoken)
    names = _with_and_without_maker(_words(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", app.name)))
    for first, *others in names:
        pattern = ""
        for word in reversed(others):
            pattern = f"(?:(?:{word}|{word[0]}){pattern}|{word[0]}{word[-1]})?"
        if len(said) >= 3 and said != first and re.fullmatch(f"(?:{first}|{first[0]}){pattern}", said):
            return True
    first = names[-1][0]
    return len(said) >= 4 and first != said and first.startswith(said)


def _is_misheard(spoken: list, app: App) -> bool:
    return any(_alike("".join(spoken), "".join(words), 3) for words in _with_and_without_maker(_words(app.name)))


def _start_is_misheard(spoken: list, app: App) -> bool:
    """The rest of the name was left out: "what's up" for WhatsApp Web."""
    words = _words(app.name)
    return any(_alike("".join(spoken), "".join(words[:n]), 4) for n in range(1, len(words)))


def _alike(said: str, name: str, consonants: int) -> bool:
    """The same consonants, in either script: "krom" and क्रोम for Chrome."""
    sound = _sound(said)
    return len(sound) >= consonants and sound == _sound(name)


def _with_and_without_maker(words: list) -> list:
    return [words, words[1:]] if len(words) > 1 and words[0] in MAKERS else [words]


HINDI = str.maketrans("कखगघचछजझटठडढणतथदधनंँपफबभमरलळवशषसह", "kkggkkjjttddnttddnnnpfbbmrllvsssh")


def _sound(text: str) -> str:
    for spelling, sound in (("ph", "f"), ("ch|ck|q", "k"), ("c(?=[eiy])", "s"), ("c", "k"), ("x", "ks"),
                            ("g(?=[eiy])|z", "j"), ("w", "v"), (r"([a-z])\1+", r"\1")):
        text = re.sub(spelling, sound, text)
    return re.sub("[^bdfgjklmnprstv0-9]", "", text.translate(HINDI))


def open_app(name: str) -> str:
    """Open the app someone means by this name. Returns the sentence to say: a question when unsure."""
    global _offered
    matches = _best(name)
    if len(matches) > 1:
        _offered = matches
        return _question(matches)
    app = matches[0]
    if is_blocked(app.name):
        raise AppError(f"{app.name} is blocked. You can allow it in Settings, under Apps.")
    if _is_gone(app):
        fresh = [new for new in list_apps(refresh=True) if new.name == app.name and not _is_gone(new)]
        if not fresh:
            raise AppError(f"{app.name} is no longer installed.")
        app = fresh[0]
    _start(app)
    return f"Opening {app.name}."


def _best(name: str) -> list:
    """The apps that fit this name, and not also the extras of one of them: Excel, not Excel Viewer."""
    matches = find(name)
    if not matches:
        list_apps(refresh=True)  # it may have been installed since the list was read
        matches = find(name)
    if not matches:
        raise AppError(f"I couldn't find an app called {' '.join(name.split())[:60]}.")
    return _without_extras(matches)


def _without_extras(matches: list) -> list:
    return [app for app in matches
            if not any(set(_words(other.name)) < set(_words(app.name)) for other in matches)]


def _question(matches: list) -> str:
    *names, last = [app.name for app in matches]
    if len(names) > 2:
        return f"I found {len(matches)} apps like that. Please say more of the name."
    return f"Did you mean {', '.join(names)} or {last}?"


_offered = []  # the apps of the last question, until the next sentence
IN_REPLIES = AROUND | set(_words("one wala wale wali vala number option yes haan i mean meant वाला वाले वाली हाँ"))
POSITIONS = [set(_words(names)) for names in (
    "first 1st 1 pehla pahla pehle pehli पहला पहले पहली",
    "second 2nd 2 dusra doosra dusre dusri doosri दूसरा दूसरे दूसरी",
    "third 3rd 3 teesra tisra teesre teesri तीसरा तीसरे तीसरी",
)]
LAST = set(_words("last aakhri akhri aakhiri आखिरी आख़िरी"))


def chosen(text: str) -> str:
    """The full name of the app that this reply picks from the last question, or "" for anything else."""
    global _offered
    offered, _offered = _offered, []
    words = [word for word in _words(text) if word not in IN_REPLIES]
    for reply in (text, " ".join(words)):
        matches = _without_extras(_match(reply, offered))
        if len(matches) == 1:
            return matches[0].name
    if len(words) == 1 and len(offered) <= 3:  # the names of more than three were not said
        for app, names in [*zip(offered, POSITIONS), *((app, LAST) for app in offered[-1:])]:
            if words[0] in names:
                return app.name
    return ""


def _is_gone(app: App) -> bool:
    """Whether Windows no longer knows this app. Explorer would start nothing and not say so."""
    if app.custom:
        return False
    shell, com, item = ctypes.WinDLL("shell32"), ctypes.WinDLL("ole32"), ctypes.c_void_p()
    ready = com.CoInitialize(None) >= 0  # every thread needs this once
    result = shell.SHParseDisplayName(rf"shell:AppsFolder\{app.target}", None, ctypes.byref(item), 0, None)
    com.CoTaskMemFree(item)
    if ready:
        com.CoUninitialize()
    return result & 0xFFFFFFFF == 0x80070002  # file not found; any other problem is left to Explorer


def _start(app: App):
    """Start this app with nothing added to it, and do not wait for it."""
    if app.custom and not os.path.isfile(app.target):
        raise AppError(f"The file for {app.name} is gone: {app.target}. Please add it again in Settings, under Apps.")
    try:
        if app.custom:
            os.startfile(app.target, cwd=os.path.dirname(app.target))
        else:
            subprocess.Popen([EXPLORER, rf"shell:AppsFolder\{app.target}"])
    except OSError as problem:
        raise AppError(f"Windows could not open {app.name}. {problem.strerror or ''}".strip()) from None


def add_app(name: str, path: str) -> None:
    """Let the assistant open a file the user chose."""
    name = " ".join(name.split())
    path = os.path.abspath(path.strip().strip('"'))  # Windows copies a path with quotes
    longest = settings.SETTINGS["custom_apps"].longest
    if not _words(name) or len(name) > longest:
        raise AppError(f"Please give the app a name of up to {longest} letters and numbers.")
    if not settings.is_app_file(path):
        raise AppError("Only .exe and .lnk files can be added.")
    if not os.path.isfile(path):
        raise AppError(f"There is no file at {path}.")
    others = {known: file for known, file in settings.load()["custom_apps"].items() if _words(known) != _words(name)}
    settings.update(custom_apps={**others, name: path})


def remove_app(name: str) -> None:
    """Forget an app the user added. Its file stays."""
    added = settings.load()["custom_apps"]
    left = {known: file for known, file in added.items() if _words(known) != _words(name)}
    if len(left) == len(added):
        raise AppError(f"You have not added an app called {name}.")
    settings.update(custom_apps=left)


def block(name: str) -> str:
    """Never open this app. Returns its full name."""
    app = _only(name)
    blocked = settings.load()["blocked_apps"]
    if not any(_is_same(app, known) for known in blocked):
        settings.update(blocked_apps=[*blocked, app])
    return app


def _is_same(name: str, blocked: str) -> bool:
    """However it is written, and with or without its maker: a block on Chrome also covers Google Chrome."""
    ways, others = (["".join(words) for words in _with_and_without_maker(_words(n))] for n in (name, blocked))
    return ways[0] in others or others[0] in ways


def is_blocked(name: str) -> bool:
    return any(_is_same(name, blocked) for blocked in settings.load()["blocked_apps"])


def allow(name: str) -> str:
    """Undo block(). Returns the full name of the app."""
    blocked = settings.load()["blocked_apps"]
    freed = [known for known in blocked if _is_same(name, known)]
    if not freed:  # a part of the name, or misheard
        name = _only(name)
        freed = [known for known in blocked if _is_same(name, known)]
    if not freed:
        raise AppError(f"{name} is not blocked.")
    settings.update(blocked_apps=[known for known in blocked if known not in freed])
    return freed[0]


def _only(name: str) -> str:
    matches = _best(name)
    if len(matches) > 1:
        raise AppError(_question(matches))
    return matches[0].name
