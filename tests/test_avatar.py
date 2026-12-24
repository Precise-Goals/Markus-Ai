import unittest

import settings
from features.avatar import AVATARS


class ListTest(unittest.TestCase):
    def test_every_gender_has_an_avatar(self):
        self.assertEqual({a.gender for a in AVATARS.values()}, set(settings.SETTINGS["gender"].choices))
