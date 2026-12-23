import os
import struct
import tempfile
import threading
import time
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import numpy as np
from chromadb import EmbeddingFunction

import settings
from Core.memory_vault import MarkusMemory
from tests import DATA


class LettersAsMeaning(EmbeddingFunction):
    """A tiny stand-in for the real language model: similar words, similar numbers."""

    def __init__(self):
        pass

    def __call__(self, texts):
        vectors = np.zeros((len(texts), 256), dtype=np.float32)
        for row, text in zip(vectors, texts):
            for word in text.lower().split():
                row[zlib.crc32(word.strip("'.:?").encode()) % 256] += 1
            row /= np.linalg.norm(row) or 1
        return list(vectors)


class MemoryTest(unittest.TestCase):
    def setUp(self):
        settings.SETTINGS_FILE.unlink(missing_ok=True)
        self.folder = tempfile.mkdtemp(dir=DATA)
        self.memory = MarkusMemory(self.folder, LettersAsMeaning())

    def talk(self, said, answered):
        self.memory._log_transaction_worker(said, answered)

    def test_recalls_a_past_conversation(self):
        self.talk("my cat is called Bruno", "What a lovely name!")
        self.assertIn("Bruno", self.memory.retrieve_context("cat called"))

    def test_memory_off(self):
        self.talk("my cat is called Bruno", "What a lovely name!")
        settings.update(memory=False)
        self.assertEqual(self.memory.retrieve_context("cat called"), "")
        self.memory.record_interaction_async("a secret", "I won't keep it.")
        self.assertEqual(self.memory.dynamic_bank.count(), 1)

    def test_lists_the_newest_first(self):
        for number in range(3):
            self.talk(f"message {number}", "ok")
            time.sleep(0.002)  # entries are named by the millisecond
        self.assertEqual(self.memory.count(), 3)
        latest = self.memory.recent(2)
        self.assertEqual(len(latest), 2)
        self.assertIn("message 2", latest[0])

    def test_erased_text_is_gone_from_the_disk(self):
        for number in range(5):
            self.talk(f"my password is SWORDFISH {number}", "noted")
        self.assertIn(b"SWORDFISH", self.everything_on_disk())
        self.memory.erase()
        self.assertNotIn(b"SWORDFISH", self.everything_on_disk())
        self.assertEqual(self.memory.count(), 0)
        self.talk("a fresh start", "hello")
        self.assertIn("fresh start", self.memory.retrieve_context("fresh start"))

    def test_index_files_hold_no_leftover_text(self):
        self.talk("my cat is called Bruno", "What a lovely name!")
        self.memory.retrieve_context("cat")
        self.memory.erase()  # makes Chroma write its index files
        headers = list(Path(self.folder).glob("*/header.bin"))
        self.assertTrue(headers)
        for header in headers:
            index = header.with_name("data_level0.bin")
            used, size = struct.unpack("<2Q", header.read_bytes()[20:36])
            self.assertFalse(any(index.read_bytes()[used * size :]))

    def test_a_sentence_being_saved_does_not_survive_an_erase(self):
        upsert, erasing = self.memory.dynamic_bank.upsert, threading.Thread(target=self.memory.erase)

        def erase_meanwhile(**entry):
            erasing.start()
            time.sleep(0.1)
            upsert(**entry)

        with patch.object(self.memory.dynamic_bank, "upsert", erase_meanwhile):
            self.talk("my password is SWORDFISH", "noted")
        erasing.join()
        self.assertEqual(self.memory.count(), 0)

    def test_starts_without_internet(self):
        class NoInternet(LettersAsMeaning):
            def __call__(self, texts):
                raise OSError("no connection")

        memory = MarkusMemory(tempfile.mkdtemp(dir=DATA), NoInternet())
        self.assertIn("no connection", memory.problem)
        self.assertEqual(memory.retrieve_context("anything"), "")

    def everything_on_disk(self):
        return b"".join(path.read_bytes() for path in Path(DATA).rglob("*") if path.is_file())

    def test_a_new_readme_replaces_the_old_one(self):
        readme = Path(self.folder, "readme.md")
        readme.write_text("# Markus\nA friendly helper for you.\n\n## Speed\nIt runs on a purple engine today.")
        self.memory.seed_self_awareness(str(readme))
        self.assertIn("purple engine", self.memory.retrieve_context("engine"))
        readme.write_text("# Markus\nA friendly helper for you.\n\n## Speed\n<img src='x'>It runs on a green engine today.")
        self.memory.seed_self_awareness(str(readme))
        context = self.memory.retrieve_context("engine")
        self.assertIn("\nIt runs on a green engine", context)
        self.assertNotIn("purple", context)

    def test_long_sections_are_cut(self):
        readme = Path(self.folder, "readme.md")
        readme.write_text("## Everything\n" + "engine details " * 1000)
        self.memory.seed_self_awareness(str(readme))
        self.assertLess(len(self.memory.retrieve_context("engine details")), 1000)
