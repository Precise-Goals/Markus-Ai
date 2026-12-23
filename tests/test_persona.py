import re
import unittest

import settings
from features.persona import MOOD_RULE, MOODS, PERSONAS, system_prompt


def prompt(**changes):
    return system_prompt({**settings.load(), **changes})


class PersonaTest(unittest.TestCase):
    def setUp(self):
        settings.SETTINGS_FILE.unlink(missing_ok=True)

    def test_every_choice_has_a_description(self):
        self.assertEqual(settings.SETTINGS["persona"].choices, tuple(PERSONAS))

    def test_persona_and_user_shape_the_prompt(self):
        text = prompt(persona="witty", username="Asha")
        self.assertIn(PERSONAS["witty"], text)
        self.assertNotIn(PERSONAS["partner"], text)
        self.assertIn("companion of Asha", text)
        self.assertIn("companion of the user", prompt())

    def test_name_and_gender(self):
        text = prompt(ai_name="Luna", gender="female")
        self.assertIn("You are Luna,", text)
        self.assertIn("You are a woman,", text)
        with self.assertRaisesRegex(ValueError, "cannot be empty"):
            settings.update(ai_name="  ")

    def test_hindi_verbs_follow_the_gender(self):
        self.assertIn("kar sakti hoon", prompt(gender="female"))
        self.assertNotIn("sakta", prompt(gender="female"))
        self.assertIn("kar sakta hoon", prompt(gender="male"))

    def test_notes(self):
        self.assertIn("wants this from you: Call me captain.", prompt(persona_notes="Call me captain."))
        self.assertNotIn("wants this", prompt())

    def test_facts(self):
        self.assertTrue(prompt(facts=["Likes tea", "Has a sister"]).endswith("- Likes tea\n- Has a sister"))

    def test_the_model_is_told_about_every_mood(self):
        self.assertEqual({f"[{mood}]" for mood in MOODS}, set(re.findall(r"\[\w+\]", MOOD_RULE)))
