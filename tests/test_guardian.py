import subprocess
import unittest
from unittest.mock import patch

from sysutils.guardian import GpuMemory, gpu_memory


class GpuMemoryTest(unittest.TestCase):
    def read(self, **run):
        with patch("shutil.which", return_value="nvidia-smi"), patch("subprocess.run", **run):
            return gpu_memory()

    def test_reads_the_first_card(self):
        done = subprocess.CompletedProcess([], 0, "NVIDIA GeForce GTX 1650, 1407, 4096\nOther, 1, 2\n")
        self.assertEqual(self.read(return_value=done), GpuMemory("NVIDIA GeForce GTX 1650", 1407, 4096))

    def test_unreadable_output_is_not_an_error(self):
        self.assertIsNone(self.read(return_value=subprocess.CompletedProcess([], 0, "")))
        self.assertIsNone(self.read(side_effect=subprocess.TimeoutExpired("nvidia-smi", 5)))

    def test_no_nvidia_card(self):
        with patch("shutil.which", return_value=None):
            self.assertIsNone(gpu_memory())
