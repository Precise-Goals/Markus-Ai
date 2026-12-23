import json
import unittest
from pathlib import Path

from Core.tools import CHOICE, EXAMPLES, INSTRUCTIONS, TOOLS, read_choice


class ChoiceTest(unittest.TestCase):
    def test_reads_the_choice(self):
        self.assertEqual(read_choice("open_app: visual studio code\n"), ("open_app", "visual studio code"))
        self.assertEqual(read_choice("system_status"), ("system_status", ""))

    def test_anything_else_is_just_talk(self):
        for line in ("", "open_app", "chat: hello", "delete_files: C:\\", "I will open it."):
            self.assertEqual(read_choice(line), ("chat", ""), line)

    def test_every_tool_is_explained_and_shown(self):
        for name in TOOLS:
            self.assertIn(f"\n{name}", INSTRUCTIONS)
            self.assertIn(f'"{name}', CHOICE)
            self.assertTrue(any(read_choice(choice)[0] == name for _, choice in EXAMPLES), name)


class PhrasesTest(unittest.TestCase):
    def test_the_phrases_are_usable(self):
        phrases = json.loads(Path(__file__).with_name("tool_phrases.json").read_text("utf-8"))
        self.assertEqual((len(phrases["tuning"]), len(phrases["fresh"])), (64, 32))
        said = [text for group in phrases.values() for text, _ in group]
        self.assertEqual(len(said), len(set(said)))
        self.assertFalse(set(said) & {text for text, _ in EXAMPLES}, "a phrase is also an example")
        for group in phrases.values():
            self.assertEqual({name for _, name in group}, set(TOOLS))
