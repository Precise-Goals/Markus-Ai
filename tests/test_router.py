import unittest
from unittest.mock import patch

from features.router import MarkusRouter
from sysutils.guardian import GpuMemory


class StatusTest(unittest.TestCase):
    def status(self, gpu):
        with patch("features.router.gpu_memory", return_value=gpu):
            return MarkusRouter().route("system status")[1]

    def test_names_only_what_was_measured(self):
        self.assertIn("using 900 of 4096 megabytes", self.status(GpuMemory("Card", 900, 4096)))
        self.assertNotIn("graphics", self.status(None))
