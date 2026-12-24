import json
import unittest
from collections import namedtuple
from pathlib import Path
from unittest.mock import patch

import settings
from Core.tools import CHOICE, EXAMPLES, INSTRUCTIONS, TOOLS, Result, ToolError, read_choice, run
from features import apps
from sysutils.guardian import GpuMemory
from tests.test_apps import start_menu


class ChoiceTest(unittest.TestCase):
    def test_reads_the_choice(self):
        self.assertEqual(read_choice("open_app: visual studio code\n"), ("open_app", "visual studio code"))
        self.assertEqual(read_choice("system_status"), ("system_status", ""))

    def test_anything_else_is_just_talk(self):
        for line in ("", "open_app", "chat: hello", "delete_files: C:\\", "I will open it."):
            self.assertEqual(read_choice(line), ("chat", ""), line)

    def test_every_tool_is_explained_and_shown(self):
        for name in TOOLS:
            self.assertIn(f"\n{name}", INSTRUCTIONS)
            self.assertIn(f'"{name}', CHOICE)
            self.assertTrue(any(read_choice(choice)[0] == name for _, choice in EXAMPLES), name)


class PhrasesTest(unittest.TestCase):
    def test_the_phrases_are_usable(self):
        phrases = json.loads(Path(__file__).with_name("tool_phrases.json").read_text("utf-8"))
        self.assertEqual((len(phrases["tuning"]), len(phrases["fresh"])), (64, 32))
        said = [text for group in phrases.values() for text, _ in group]
        self.assertEqual(len(said), len(set(said)))
        self.assertFalse(set(said) & {text for text, _ in EXAMPLES}, "a phrase is also an example")
        for group in phrases.values():
            self.assertEqual({name for _, name in group}, set(TOOLS))


class RunTest(unittest.TestCase):
    def setUp(self):
        settings.SETTINGS_FILE.unlink(missing_ok=True)

    def test_talk_needs_no_tool(self):
        self.assertEqual(run("chat", ""), Result())

    def test_an_unknown_tool_says_so(self):
        for name in ("delete_files", "", "run"):
            with self.assertRaisesRegex(ToolError, "I can't do that yet"):
                run(name, "C:\\")

    def test_opens_an_app(self):
        apps._start_apps = None
        with start_menu({"Spotify": "Spotify.App", "Git Bash": "Bash", "Git GUI": "Gui"}), \
                patch("subprocess.Popen") as popen, patch("os.startfile") as startfile, \
                patch.object(apps, "_is_gone", return_value=False):
            self.assertEqual(run("open_app", "git"), Result(say="Did you mean Git Bash or Git GUI?"))
            for name in ("telegram", "C:\\Windows\\System32\\cmd.exe"):
                with self.assertRaisesRegex(ToolError, "I couldn't find an app called"):
                    run("open_app", name)
            popen.assert_not_called()
            self.assertEqual(run("open_app", "spotify"), Result(say="Opening Spotify."))
            popen.assert_called_once_with([apps.EXPLORER, "shell:AppsFolder\\Spotify.App"])
            startfile.assert_not_called()

    def status(self, battery=None, card=None):
        gb, numbers = 1024 ** 3, namedtuple("Numbers", "used total free percent power_plugged")
        with patch("Core.tools.psutil") as psutil, patch("Core.tools.gpu_memory", return_value=card):
            psutil.sensors_battery.return_value = battery and numbers(0, 0, 0, *battery)
            psutil.virtual_memory.return_value = numbers(9.2 * gb, 15.7 * gb, 0, 0, None)
            psutil.disk_usage.return_value = numbers(0, 0, 120.4 * gb, 0, None)
            psutil.cpu_percent.return_value = 11.6
            return run("system_status", "").say

    def test_system_status_names_only_what_was_measured(self):
        rest = "he processor is 12 percent busy, 9 of 16 gigabytes of memory are in use"
        self.assertEqual(self.status(), f"T{rest}, and 120 gigabytes are free on drive C.")
        self.assertEqual(
            self.status((80, True), GpuMemory("Card", 1229, 4096)),
            f"The battery is at 80 percent and plugged in. T{rest}, "
            "the graphics card uses 1.2 of 4, and 120 gigabytes are free on drive C.",
        )
        self.assertIn("at 7 percent and not plugged in.", self.status((7, False)))
