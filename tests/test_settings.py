import json
import unittest

import settings


class SettingsTest(unittest.TestCase):
    def setUp(self):
        for path in settings.DATA_ROOT.glob("settings.json*"):
            path.unlink()

    def write(self, text):
        settings.DATA_ROOT.mkdir(parents=True, exist_ok=True)
        settings.SETTINGS_FILE.write_text(text, "utf-8")

    def saved(self):
        return json.loads(settings.SETTINGS_FILE.read_text("utf-8"))

    def test_defaults_without_a_file(self):
        self.assertEqual(settings.load()["theme"], "dark")

    def test_a_change_survives_a_reload(self):
        settings.update(theme="light")
        self.assertEqual(settings.load()["theme"], "light")

    def test_keys_from_a_newer_version_are_kept(self):
        self.write('{"from_the_future": 1}')
        settings.update(theme="light")
        self.assertEqual(self.saved(), {"from_the_future": 1, "theme": "light"})
