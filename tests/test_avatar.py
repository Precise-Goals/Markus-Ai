import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import settings
from Core.downloads import DownloadError
from features import avatar
from features.avatar import AVATARS
from tests import DATA

LIST = {"FileReferences": {
    "Moc": "Ren.moc3", "Textures": ["Ren.2048/texture_00.png"], "Physics": "Ren.physics3.json",
    "Expressions": [{"Name": "exp_01", "File": "expressions/exp_01.exp3.json"}],
    "Motions": {"Idle": [{"File": "motions/mtn_01.motion3.json", "Sound": "sounds/hello.wav"}]},
}}
FILES = ["Ren.model3.json", "Ren.moc3", "Ren.2048/texture_00.png", "Ren.physics3.json",
         "expressions/exp_01.exp3.json", "motions/mtn_01.motion3.json"]


class ListTest(unittest.TestCase):
    def test_every_gender_has_an_avatar(self):
        self.assertEqual({a.gender for a in AVATARS.values()}, set(settings.SETTINGS["gender"].choices))


class DownloadTest(unittest.TestCase):
    """Downloads Ren from a pretend server that holds LIST and one short text per file."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(dir=DATA))
        self.folder = self.root / "avatars" / "ren"
        self.server = {file: file for file in FILES} | {"Ren.model3.json": json.dumps(LIST)}
        self.asked, self.broken = [], None
        size = sum(map(len, self.server.values()))
        for patcher in (patch.object(avatar, "DATA_ROOT", self.root), patch.object(avatar, "fetch", self.fetch),
                        patch.dict(AVATARS, ren=AVATARS["ren"]._replace(size=size))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def fetch(self, url, dest, size=0, sha256="", on_progress=None, cancelled=None):
        file = url.removeprefix(f"{avatar.SOURCE}/Ren/")
        self.asked.append(file)
        if dest.exists():
            return
        if file == self.broken or cancelled():
            raise DownloadError("The connection was lost.")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(self.server[file])
        on_progress(len(self.server[file]), 0)

    def test_everything_but_the_sounds_arrives(self):
        self.assertFalse(avatar.installed("ren"))
        seen = []
        avatar.download("ren", lambda done, total: seen.append((done, total)))
        self.assertEqual(self.asked, FILES)
        self.assertTrue(avatar.installed("ren"))
        self.assertEqual([p.name for p in self.folder.parent.iterdir()], ["ren"])
        size = AVATARS["ren"].size
        self.assertEqual(seen, sorted(seen))
        self.assertEqual(seen[-1], (size, size))

    def test_half_a_download_does_not_count_and_is_continued(self):
        self.broken = "Ren.physics3.json"
        with self.assertRaisesRegex(DownloadError, "connection was lost"):
            avatar.download("ren")
        self.assertFalse(avatar.installed("ren"))
        self.assertFalse(self.folder.exists())
        self.broken, before = None, (self.folder.with_name("ren.part") / "Ren.moc3").stat().st_mtime_ns
        avatar.download("ren")
        self.assertTrue(avatar.installed("ren"))
        self.assertEqual((self.folder / "Ren.moc3").stat().st_mtime_ns, before)

    def test_a_missing_file_is_noticed_and_repaired(self):
        avatar.download("ren")
        (self.folder / "Ren.moc3").unlink()
        self.assertFalse(avatar.installed("ren"))
        avatar.download("ren")
        self.assertTrue(avatar.installed("ren"))

    def test_no_file_may_leave_the_folder(self):
        for bad in ("../../settings.json", "..", "a/../../b", "C:/Windows/x.dll", "C:x", "/x", "//server/x", "a\\..\\b",
                    "a//b", "", "a/", 5, None):
            shutil.rmtree(self.root)
            self.asked.clear()
            self.server["Ren.model3.json"] = json.dumps({"FileReferences": {**LIST["FileReferences"], "Physics": bad}})
            with self.subTest(bad), self.assertRaisesRegex(DownloadError, "arrived damaged"):
                avatar.download("ren")
            self.assertEqual(self.asked, ["Ren.model3.json"])
            self.assertEqual(list(self.root.rglob("*.*")), [])

    def test_a_web_page_instead_of_the_files_is_thrown_away(self):
        for page in ("<html>Sign in</html>", "[]", "{}"):
            self.server["Ren.model3.json"] = page
            with self.subTest(page), self.assertRaisesRegex(DownloadError, "arrived damaged"):
                avatar.download("ren")
            self.assertEqual(list(self.folder.parent.iterdir()), [])
        self.server["Ren.model3.json"] = json.dumps(LIST)
        self.server["Ren.2048/texture_00.png"] = "<html>"
        with self.assertRaisesRegex(DownloadError, "arrived damaged"):
            avatar.download("ren")
        self.assertFalse(avatar.installed("ren"))
