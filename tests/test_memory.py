import os
import tempfile
import time
import unittest
import zlib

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
