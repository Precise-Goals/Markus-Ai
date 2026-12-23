import unittest

import settings
from features.persona import PERSONAS, system_prompt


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
