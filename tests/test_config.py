import unittest
from pathlib import Path

import config
from tests import DATA


class DataFolderTest(unittest.TestCase):
    def test_data_stays_out_of_the_project(self):
        self.assertEqual(config.DATA_DIR, DATA)
