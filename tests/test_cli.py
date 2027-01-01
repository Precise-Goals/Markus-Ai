import contextlib
import io
import unittest
from collections import namedtuple
from pathlib import Path
from unittest.mock import patch

import cli
import settings
from Core import llama_server
from Core.downloads import Component, DownloadError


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
            (("memory", "forget", "seven"), "no fact number"),
            (("models", "use", "nothing"), "no model called nothing"),
            (("apps", "add", "game"), "a name and a file"),
        ):
            text, code = self.run_it(*words)
            self.assertIn(reason, text)
            self.assertNotIn("Traceback", text)
            self.assertEqual(code, 1, words)
        self.assertFalse(settings.SETTINGS_FILE.exists())

    def test_facts(self):
        self.run_it("memory", "add", "Likes", "green", "tea")
        self.assertEqual(settings.load()["facts"], ["Likes green tea"])
        with patch.object(cli, "_vault") as vault:
            vault().count.return_value = 2
            vault().recent.return_value = ["new", "old"]
            text = self.run_it("memory")[0]
        self.assertIn("1. Likes green tea", text)
        self.assertLess(text.index("old"), text.index("new"))
        self.assertIn("Forgotten: Likes green tea", self.run_it("memory", "forget", "1")[0])

    def test_erasing_needs_a_yes(self):
        with patch.object(cli, "_vault") as vault:
            self.run_it("memory", "erase", typed=["n"])
            vault().erase.assert_not_called()
            self.run_it("memory", "erase", typed=["y"])
            vault().erase.assert_called_once()
            with patch.object(cli, "older_copies", return_value=[Path("D:/old/chroma_db")]):
                self.assertIn("chroma_db", self.run_it("memory", "erase", "--yes")[0])

    def test_setup_downloads_only_after_a_yes(self):
        part = Component("m", "Chat model", "https://example.com/m", 10, "", Path("m"))
        with patch.object(cli, "missing", return_value=[part]), patch.object(cli, "install") as install, \
                patch("features.avatar.installed", return_value=False), patch("features.avatar.download") as avatar:
            self.assertEqual(self.run_it("setup", typed=["no"])[1], 1)
            install.assert_not_called()
            text, code = self.run_it("setup", typed=["yes", "no"])
            self.assertEqual(code, 0)
            install.assert_called_once()
            avatar.assert_not_called()
            self.assertIn("Live2D", text)
            install.side_effect = DownloadError("The disk is full.")
            self.assertEqual(self.run_it("setup", "--yes")[1], 1)

    def test_models(self):
        folder = Path(settings.DATA_ROOT, "models")
        found = {name: llama_server.Model(folder / f"{name}.gguf", eyes) for name, eyes in
                 (("small", None), ("seeing", folder / "mmproj.gguf"))}
        folder.mkdir(parents=True, exist_ok=True)
        for model in found.values():
            model.path.write_bytes(b"GGUF")
            self.addCleanup(model.path.unlink)
        with patch.object(cli, "find_models", return_value=found), \
                patch.object(cli, "pick", side_effect=lambda purpose: "seeing" if purpose == "vision" else "small"):
            text = self.run_it("models")[0]
            self.assertIn("small  (0.0 GB)  <- used for talking", text)
            self.assertIn("seeing  (0.0 GB, can see)  <- used for the screen", text)
            self.assertIn("cannot see", self.run_it("models", "use", "small", "--vision")[0])
            self.assertEqual(self.run_it("models", "use", "Seeing", "--vision")[1], 0)
        self.assertEqual((settings.load()["vision_model"], settings.load()["chat_model"]), ("seeing", ""))

    def test_apps(self):
        with patch.object(cli.apps, "list_apps", return_value=[cli.apps.App("Chrome", "chrome"),
                                                               cli.apps.App("My game", "D:\\game.exe", True)]):
            settings.update(blocked_apps=["Chrome"])
            self.assertEqual(self.run_it("apps")[0], "Chrome  [blocked]\nMy game  (D:\\game.exe)\n")
            self.assertIn("Chrome is blocked", self.run_it("apps", "open", "chrome")[0])
            self.assertIn("may be opened again", self.run_it("apps", "allow", "chrome")[0])
        self.assertEqual(settings.load()["blocked_apps"], [])

    def test_doctor_fails_only_for_what_is_needed(self):
        from sysutils import doctor

        def broken():
            raise llama_server.EngineError("The engine is missing. Run: markus-ai setup")

        ram = namedtuple("Ram", "available")
        with patch.object(doctor, "_answer"), patch.object(doctor, "_sound", return_value="Windows has none."), \
                patch.object(doctor, "gpu_memory", return_value=None), \
                patch.object(doctor.psutil, "virtual_memory", return_value=ram(1.5 * 1024 ** 3)), \
                patch.object(llama_server, "pick"), patch.object(llama_server, "engine_path") as engine:
            text, code = self.run_it("doctor")
            self.assertEqual(code, 0, text)
            self.assertIn("note     Memory (RAM): Only 1.5 GB is free", text)
            self.assertIn("ok       Settings", text)
            engine.side_effect = broken
            text, code = self.run_it("doctor")
            self.assertEqual(code, 1)
            self.assertIn("PROBLEM  AI engine: The engine is missing. Run: markus-ai setup", text)

    def test_one_question_prints_only_the_answer(self):
        class Core:
            def __init__(self, on_event, hear, speak):
                self.on_event = on_event

            def start(self):
                self.on_event("word", "Hello.")
                self.on_event("answer", "Hello.")

            def respond(self, text):
                for event in (("heard", text), ("mood", "happy"), ("word", "Hi "), ("word", "there."), ("answer", "Hi there.")):
                    self.on_event(*event)

            def shutdown(self):
                pass

        with patch("markus_core.MarkusCore", Core):
            self.assertEqual(self.run_it("chat", "hello"), ("Hi there.\n", 0))
            self.assertEqual(self.run_it("chat", "--plain", typed=["hello"]),
                             ("Markus: Hello.\nMarkus: Hi there.\n\n", 0))
            self.assertIn("You: hello\nMarkus: Hi there.\n", self.run_it("talk", "--plain", typed=["hello"])[0])

    def test_the_window_opens_without_a_command(self):
        with patch.object(cli, "window", return_value=0) as window:
            self.run_it()
        window.assert_called_once()


if __name__ == "__main__":
    unittest.main()
