import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import psutil

import settings
from Core import llama_server
from Core.llama_server import EngineError
from tests import DATA


class ModelsTest(unittest.TestCase):
    def setUp(self):
        settings.SETTINGS_FILE.unlink(missing_ok=True)
        self.folder = Path(tempfile.mkdtemp(dir=DATA))
        patcher = patch.object(llama_server, "MODELS_DIR", str(self.folder))
        patcher.start()
        self.addCleanup(patcher.stop)

    def add(self, *names):
        for name in names:
            path = self.folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"GGUF")

    def test_finds_models_and_their_eyes(self):
        self.add("a/Tiny-Q4_K_M.gguf", "SeeAll-2B-Q4_K_M.gguf", "mmproj-SeeAll-2B-Q8_0.gguf")
        models = llama_server.find_models()
        self.assertEqual(set(models), {"tiny-q4_k_m", "seeall-2b-q4_k_m"})
        self.assertIsNone(models["tiny-q4_k_m"].mmproj)
        self.assertEqual(models["seeall-2b-q4_k_m"].mmproj.name, "mmproj-SeeAll-2B-Q8_0.gguf")
        self.assertEqual(llama_server.pick("vision"), "seeall-2b-q4_k_m")
        settings.update(chat_model="tiny-q4_k_m")
        self.assertEqual(llama_server.pick("chat"), "tiny-q4_k_m")
        self.assertEqual(llama_server.pick("vision"), "seeall-2b-q4_k_m")

    def test_eyes_with_a_general_name(self):
        self.add("v/model-q4.gguf", "v/mmproj-model-f16.gguf")
        self.assertIsNotNone(llama_server.find_models()["model-q4"].mmproj)

    def test_missing_files_are_named(self):
        with self.assertRaisesRegex(EngineError, "markus-ai setup"):
            llama_server.engine_path()
        with self.assertRaisesRegex(EngineError, "No chat model"):
            llama_server.pick("chat")
        self.add("tiny.gguf")
        settings.update(chat_model="gone")
        with self.assertRaisesRegex(EngineError, "gone was moved or deleted"):
            llama_server.pick("chat")

    def test_the_best_standard_model_talks_and_sees(self):
        self.add("qwen2.5-1.5b-instruct-q4_k_m.gguf", "a/see-q4.gguf", "a/mmproj-see-q8.gguf")
        self.assertEqual(llama_server.pick("chat"), "qwen2.5-1.5b-instruct-q4_k_m")
        self.assertEqual(llama_server.pick("vision"), "see-q4")
        self.add("gemma-4-E2B-it-Q4_0.gguf", "mmproj-gemma-4-E2B-it-Q8_0.gguf")
        self.assertEqual(llama_server.pick("chat"), "gemma-4-e2b-it-q4_0")
        self.assertEqual(llama_server.pick("vision"), "gemma-4-e2b-it-q4_0")

    def test_model_list(self):
        self.add("tiny.gguf", "see-q4.gguf", "mmproj-see-q8.gguf")
        settings.update(context=2048, chat_model="tiny")
        with patch.object(llama_server, "_small_card", return_value=True):
            chat, vision = sorted(llama_server.model_list().strip().split("\n\n"), reverse=True)
        self.assertIn("[tiny]", chat)
        self.assertIn("c = 4096\nparallel = 2\nload-on-startup = true", chat)
        self.assertIn("mmproj-see-q8.gguf\nno-mmproj-offload = true", vision)
        self.assertNotIn("load-on-startup", vision)

    def test_names_the_engine_cannot_read(self):
        self.add("tiny.gguf", "c#/other.gguf", "odd [1].gguf")
        settings.update(chat_model="tiny")
        self.assertEqual(llama_server.model_list().count("model = "), 1)
        for name in ("other", "odd [1]"):
            settings.update(chat_model=name)
            with self.assertRaisesRegex(EngineError, "Please rename or move"):
                llama_server.model_list()

class EngineTest(unittest.TestCase):
    def setUp(self):
        self.use()

    def use(self, *extra):
        fake = [sys.executable, str(Path(__file__).with_name("fake_engine.py")), *extra]
        patcher = patch.object(llama_server, "_command", return_value=fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def start(self):
        engine = llama_server._start("[tiny]\n")
        self.addCleanup(psutil.Process(engine.pid).kill)
        return engine

    def test_only_the_right_key_is_accepted(self):
        engine = self.start()
        self.assertTrue(llama_server._answers(engine))
        self.assertFalse(llama_server._answers(engine._replace(key="wrong")))
        self.assertNotIn(engine.key, " ".join(psutil.Process(engine.pid).cmdline()))
