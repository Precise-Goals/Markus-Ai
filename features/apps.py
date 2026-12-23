"""Finds and opens the apps of this computer. Only known apps, never a path or a command."""

import json
import os
import re
import subprocess
from typing import NamedTuple

# With the full path, so a file of the same name in the current folder is never used.
WINDOWS = os.environ.get("SystemRoot", r"C:\Windows")
POWERSHELL = WINDOWS + r"\System32\WindowsPowerShell\v1.0\powershell.exe"
LIST_COMMAND = "[Console]::OutputEncoding = [Text.Encoding]::UTF8; ConvertTo-Json @(Get-StartApps)"

PROGRAMS = (".exe", ".msc", ".bat", ".cmd", ".lnk")


class AppError(ValueError):
    """Nothing was opened or changed. The message is one plain sentence for the user."""


class App(NamedTuple):
    name: str
    target: str  # what Windows calls it: an app id, or the path of a file the user added
    custom: bool = False


_start_apps = []  # reading the Start menu takes about 1.5 seconds


def list_apps(refresh: bool = False) -> list:
    """Every app that can be opened, by name."""
    global _start_apps
    if refresh or not _start_apps:
        _start_apps = _read_start_menu()
    return sorted(_start_apps, key=lambda app: app.name.casefold())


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
