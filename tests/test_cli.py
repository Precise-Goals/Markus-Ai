import contextlib
import io
import unittest
from unittest.mock import patch

import cli


class CliTest(unittest.TestCase):
    def run_it(self, *words, typed=()):
        """What the command prints, and its exit code."""
        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), \
                patch("builtins.input", side_effect=[*typed, EOFError]):
            code = cli.main(list(words))
        out.seek(0)
        return out.read(), code

    def test_the_window_opens_without_a_command(self):
        with patch.object(cli, "window", return_value=0) as window:
            self.run_it()
        window.assert_called_once()


if __name__ == "__main__":
    unittest.main()
