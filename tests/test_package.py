import tempfile
import unittest
from pathlib import Path

from tests.check_package import private_files


class PackageTest(unittest.TestCase):
    def test_finds_private_files_and_leaves_libraries_alone(self):
        private = ["_internal/.env", "_internal/data/memory.txt", "settings.json", "_internal/chroma_db/chroma.sqlite3",
                   "_internal/live2d/haru.moc3", "models/chat.gguf"]
        fine = ["Markus.exe", "_internal/chromadb/data/schema.sql", "_internal/assets/logo.png"]
        with tempfile.TemporaryDirectory() as folder:
            for name in private + fine:
                Path(folder, name).parent.mkdir(parents=True, exist_ok=True)
                Path(folder, name).touch()
            self.assertEqual(sorted(private_files(Path(folder))), sorted(private))


if __name__ == "__main__":
    unittest.main()
