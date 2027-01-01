import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import config
import settings
from tests import DATA


class DataFolderTest(unittest.TestCase):
    def test_data_stays_out_of_the_project(self):
        self.assertEqual(config.DATA_DIR, DATA)

    def test_old_data_is_copied_once(self):
        with tempfile.TemporaryDirectory() as old:
            store = Path(old, "data", "chroma_db")
            store.mkdir(parents=True)
            (store / "chroma.sqlite3").write_text("first")
            copy = Path(DATA, "chroma_db", "chroma.sqlite3")
            self.addCleanup(shutil.rmtree, copy.parent)
            config.adopt_old_data(old)
            self.assertEqual(copy.read_text(), "first")
            (store / "chroma.sqlite3").write_text("changed later")
            config.adopt_old_data(old)
            self.assertEqual(copy.read_text(), "first")
            self.assertTrue(store.exists())

    def test_a_failed_copy_does_not_stop_the_start(self):
        with tempfile.TemporaryDirectory() as old:
            Path(old, "data").mkdir()
            log, copy = Path(old, "data", "interaction_log.jsonl"), Path(DATA, "interaction_log.jsonl")
            log.write_text("kept")
            copy.unlink(missing_ok=True)
            with patch("shutil.copy2", side_effect=PermissionError("in use")):
                config.adopt_old_data(old)
            self.assertFalse(copy.exists())
            config.adopt_old_data(old)
            self.assertEqual(copy.read_text(), "kept")
            copy.unlink()

    def test_bundled_files_exist(self):
        self.assertTrue(Path(config.ASSETS_DIR, "logo.png").exists())
        self.assertTrue(list(Path(config.FONTS_DIR).glob("Poppins-*.ttf")))

    def test_models_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            settings.update(models_dir=f'"{folder}"')  # Windows copies a path with quotes
            self.assertEqual(config._models_dir(), folder)
        self.assertNotEqual(config._models_dir(), folder)  # it was deleted
        with self.assertRaisesRegex(ValueError, "folder that exists"):
            settings.update(models_dir=folder)

    def test_old_name_is_kept_unless_a_new_one_exists(self):
        with tempfile.TemporaryDirectory() as old:
            Path(old, "config").mkdir()
            Path(old, "config", "user_profile.json").write_text('{"username": "Asha"}')
            settings.SETTINGS_FILE.unlink(missing_ok=True)
            config.adopt_old_data(old)
            self.assertEqual(settings.load()["username"], "Asha")
            for name in ("Ravi", ""):  # changed, then removed by the user
                settings.update(username=name)
                config.adopt_old_data(old)
                self.assertEqual(settings.load()["username"], name)
