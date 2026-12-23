import io
import unittest
from unittest.mock import patch

from sysutils import safe_print


class SafePrintTest(unittest.TestCase):
    def test_no_console(self):
        with patch("sys.stdout", None):
            safe_print("hello")

    def test_console_that_cannot_show_hindi(self):
        raw = io.BytesIO()
        with patch("sys.stdout", io.TextIOWrapper(raw, encoding="cp1252")) as out:
            safe_print("नमस्ते", end="")
            out.flush()
            self.assertEqual(raw.getvalue().decode("utf-8"), "नमस्ते")
