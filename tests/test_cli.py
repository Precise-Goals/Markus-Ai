import contextlib
import io
import unittest
from unittest.mock import patch

import cli
import settings


class CliTest(unittest.TestCase):
    def setUp(self):
        settings.SETTINGS_FILE.unlink(missing_ok=True)

    def run_it(self, *words, typed=()):
        """What the command prints, and its exit code."""
        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), \
                patch("builtins.input", side_effect=[*typed, EOFError]):
            code = cli.main(list(words))
        out.seek(0)
        return out.read(), code

    def test_settings_are_shared_with_the_window(self):
        self.assertIn("persona = witty", self.run_it("settings", "persona", "witty")[0])
        self.assertEqual(settings.load()["persona"], "witty")
        self.run_it("settings", "memory", "off")
        self.assertIs(settings.load()["memory"], False)
        everything, code = self.run_it("settings")
        self.assertEqual(code, 0)
        for key in settings.SETTINGS:
            self.assertIn(f"{key} = ", everything)

    def test_settings_are_shown_in_plain_words(self):
        settings.update(facts=["Likes tea", "Has a sister"])
        self.assertIn("facts = Likes tea; Has a sister", self.run_it("settings", "facts")[0])
        self.assertIn("memory = on", self.run_it("settings", "memory")[0])
        self.assertIn("username = (empty)", self.run_it("settings", "username", "")[0])

    def test_mistakes_are_explained_and_change_nothing(self):
        for words, reason in (
            (("settings", "persona", "evil"), "one of"),
            (("settings", "voise"), "no setting called voise"),
            (("settings", "facts", "x"), "markus-ai memory"),
        ):
            text, code = self.run_it(*words)
            self.assertIn(reason, text)
            self.assertNotIn("Traceback", text)
            self.assertEqual(code, 1, words)
        self.assertFalse(settings.SETTINGS_FILE.exists())

    def test_the_window_opens_without_a_command(self):
        with patch.object(cli, "window", return_value=0) as window:
            self.run_it()
        window.assert_called_once()


if __name__ == "__main__":
    unittest.main()
