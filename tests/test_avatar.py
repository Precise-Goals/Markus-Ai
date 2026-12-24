import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

import settings
from Core.downloads import DownloadError
from features import avatar
from features.avatar import AVATARS, AvatarError, AvatarRenderer, _ease, _view
from features.persona import MOODS
from tests import DATA

LIST = {"FileReferences": {
    "Moc": "Ren.moc3", "Textures": ["Ren.2048/texture_00.png"], "Physics": "Ren.physics3.json",
    "Expressions": [{"Name": "exp_01", "File": "expressions/exp_01.exp3.json"}],
    "Motions": {"Idle": [{"File": "motions/mtn_01.motion3.json", "Sound": "sounds/hello.wav"}]},
}, "Groups": [{"Name": "LipSync", "Ids": ["ParamMouthOpenY"]}]}
FILES = ["Ren.model3.json", "Ren.moc3", "Ren.2048/texture_00.png", "Ren.physics3.json",
         "expressions/exp_01.exp3.json", "motions/mtn_01.motion3.json"]


class ListTest(unittest.TestCase):
    def test_every_gender_has_an_avatar(self):
        self.assertEqual({a.gender for a in AVATARS.values()}, set(settings.SETTINGS["gender"].choices))

    def test_the_avatar_follows_the_gender_unless_the_user_chose_one(self):
        self.assertEqual(settings.SETTINGS["avatar"].choices, ("auto", *AVATARS))
        s = settings.load()
        chosen = [avatar.pick({**s, "gender": gender}) for gender in ("female", "male", "neutral")]
        self.assertEqual(chosen, ["haru", "ren", "wanko"])
        self.assertEqual(avatar.pick({**s, "gender": "male", "avatar": "mao"}), "mao")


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


class FailureTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(dir=DATA))
        patcher = patch.object(avatar, "DATA_ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_an_avatar_that_is_not_there(self):
        with self.assertRaisesRegex(AvatarError, "Ren is not downloaded yet"):
            AvatarRenderer("ren", 100)

    def test_a_damaged_model_never_reaches_the_renderer(self):
        for file in FILES:
            path = self.root / "avatars" / "ren" / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(LIST) if file == "Ren.model3.json" else "damaged")
        with patch.object(avatar, "_opengl") as opengl, self.assertRaisesRegex(AvatarError, "files are damaged"):
            AvatarRenderer("ren", 100)
        opengl.assert_not_called()

    def test_no_opengl(self):
        with patch.object(avatar, "QGuiApplication"), patch.object(avatar, "QOffscreenSurface"), \
                patch.object(avatar, "QOpenGLContext") as context, patch.dict(sys.modules, live2d=Mock()):
            context.return_value.create.return_value = False
            with self.assertRaisesRegex(AvatarError, "OpenGL did not start"):
                avatar._opengl()

    def test_nothing_is_printed(self):
        code = ("import os, features.avatar as a\n"
                "with a._silence(): os.write(1, b'native'); os.write(2, b'log'); import live2d; print('banner')\n"
                "os.write(1, b'after')")
        done = subprocess.run([sys.executable, "-W", "ignore", "-c", code], capture_output=True, timeout=60,
                              env={**os.environ, "PYTHONPATH": os.getcwd()})
        self.assertEqual((done.stdout, done.stderr), (b"after", b""))


class FramingTest(unittest.TestCase):
    def test_the_mouth_is_in_the_middle_and_the_head_fits(self):
        """A figure from row 40 to 360 with a wide bun on its left side and its mouth at column 230."""
        silent = np.zeros((400, 400, 4), np.uint8)
        silent[40:361, 200:260] = silent[60:120, 100:200] = 255
        speaking = silent.copy()
        speaking[80:84, 220:240, :3] = 0
        zoom, x, y = _view(silent, speaking, (-0.05, 0.2))

        def seen(column, row):  # where a point of the figure ends up, 0..1 from the left and the top
            return ((column / 200 - 1) * zoom + x + 1) / 2, (1 - ((1 - row / 200) * zoom + y)) / 2
        self.assertAlmostEqual(seen(230, 0)[0], 0.5)
        self.assertAlmostEqual(seen(0, 40)[1], 0.05 / 0.25)
        self.assertAlmostEqual(seen(0, 40 + 320 * 0.2)[1], 1)

    def test_an_empty_picture(self):
        with self.assertRaises(ValueError):
            _view(np.zeros((9, 9, 4), np.uint8), np.zeros((9, 9, 4), np.uint8), (0, 1))


class LifeTest(unittest.TestCase):
    """Runs the real renderer on a pretend Live2D model."""

    def renderer(self, name="haru", ids=()):
        self.model = Mock()
        self.model.IsMotionFinished.return_value = False
        self.model.GetParamIds.return_value = ids
        self.mouths = mouths = []

        def draw(renderer, mouth):
            mouths.append(mouth)
            picture = np.full((8, 8, 4), 255, np.uint8)
            picture[4, 4, :3] = int(mouth * 200)
            return picture

        listed = Path(tempfile.mkdtemp(dir=DATA)) / "list.json"
        listed.write_text(json.dumps(LIST))
        live2d = Mock(Model=Mock(return_value=self.model))
        for patcher in (patch.object(avatar, "_opengl", lambda: (live2d, Mock(), Mock(), Mock())),
                        patch.object(avatar, "installed", return_value=True),
                        patch.object(avatar, "_files", return_value=[]),
                        patch.object(avatar, "_manifest", return_value=listed),
                        patch.object(avatar, "QOpenGLFramebufferObject"),
                        patch.object(AvatarRenderer, "_draw", draw)):
            patcher.start()
            self.addCleanup(patcher.stop)
        return AvatarRenderer(name, 8)

    def angles(self, name):
        """Every value given to this parameter, frame by frame."""
        return [call.args[1] for call in self.model.AddParamById.call_args_list if call.args[0] == name]

    def test_the_next_idle_motion_starts_when_one_ends(self):
        renderer = self.renderer()
        renderer.frame(0.03, 0)
        self.model.StartRandomMotion.assert_not_called()
        self.model.IsMotionFinished.return_value = True
        renderer.frame(0.03, 0)
        self.model.StartRandomMotion.assert_called_once_with("Idle", 1)

    def test_a_long_pause_does_not_make_her_jump(self):
        renderer = self.renderer()
        renderer.frame(60, 0)
        self.model.UpdateMotion.assert_called_once_with(0.1)

    def test_the_mouth_follows_the_voice(self):
        for rate in (15, 30, 60):
            renderer = self.renderer()
            for _ in range(rate):
                renderer.frame(1 / rate, 3)
            opening = self.mouths[2:]  # the first two pictures were for the framing
            for _ in range(rate):
                renderer.frame(1 / rate, -1)
            closing = self.mouths[2 + rate:]
            with self.subTest(rate):
                self.assertGreater(opening[round(rate * 0.13)], 0.9)
                self.assertLess(closing[round(rate * 0.13)], 0.1)
                self.assertEqual(opening, sorted(opening))
                self.assertLessEqual(opening[-1], 1)
                self.assertGreaterEqual(closing[-1], 0)

    def test_syllables_show_but_flutter_does_not(self):
        def swing(wave):
            mouth, seen = np.zeros(2), []
            for step in range(180):
                _ease(mouth, wave(step / 60), 40, 1 / 60)
                seen.append(mouth[0])
            return np.ptp(seen[60:])
        self.assertGreater(swing(lambda t: 0.5 + 0.5 * np.sin(2 * np.pi * 5 * t)), 0.55)
        self.assertLess(swing(lambda t: 0.5 + 0.5 * np.sin(2 * np.pi * 15 * t)), 0.2)

    def test_every_mood_has_a_look(self):
        for name, one in AVATARS.items():
            renderer = self.renderer(name)
            for mood in MOODS:
                self.model.reset_mock()
                renderer.set_mood(mood)
                shown = [call.args for call in self.model.SetExpression.call_args_list]
                with self.subTest(name, mood=mood):
                    self.assertLessEqual(set(one.moods), set(MOODS))
                    if one.moods:
                        self.assertEqual(shown[-1], (one.moods.get(mood, one.moods["neutral"]),
                                                     4000 if mood == "happy" else -1))
                    else:
                        self.assertEqual(shown, [])

    def test_a_gesture_uses_only_suitable_motions(self):
        for name, one in AVATARS.items():
            renderer = self.renderer(name, ("PARAM_ANGLE_X",) if name == "wanko" else ())
            for _ in range(30):
                renderer.gesture()
            started = {call.args for call in self.model.StartMotion.call_args_list}
            self.assertEqual(started, {("TapBody", number, 2) for number in one.gestures})

    def test_an_avatar_without_such_motions_nods(self):
        renderer = self.renderer("ren")
        renderer.gesture()
        for _ in range(60):
            renderer.frame(1 / 30, 0)
        nod = self.angles("ParamAngleY")
        self.assertLess(min(nod), -8)
        self.assertAlmostEqual(nod[-1], 0, places=1)

    def test_the_eyes_arrive_before_the_head(self):
        renderer = self.renderer()
        renderer.look(5, -0.5)
        for _ in range(60):
            renderer.frame(1 / 30, 0)
        eyes, head = self.angles("ParamEyeBallX"), self.angles("ParamAngleX")
        self.assertGreater(eyes[5], 0.7)
        self.assertLess(head[5], 12)
        self.assertEqual(head, sorted(head))
        self.assertAlmostEqual(eyes[-1], 1, places=2)
        self.assertAlmostEqual(head[-1], 20, places=1)
        self.assertAlmostEqual(self.angles("ParamAngleY")[-1], -10, places=1)

    def test_older_avatars_use_other_names(self):
        renderer = self.renderer("wanko", ("PARAM_ANGLE_X",))
        renderer.look(1, 0)
        renderer.frame(0.1, 0)
        self.assertGreater(self.angles("PARAM_EYE_BALL_X")[0], 0)
        self.assertGreater(self.angles("PARAM_BODY_ANGLE_X")[0], 0)
