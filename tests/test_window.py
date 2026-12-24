import os
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import numpy as np
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

import settings
from features.avatar import AvatarError
from ui import face, theme
from ui.face import Face
from ui.ring import REST, RadialSpectrumWidget
from ui.talk import TalkPage

qt = QApplication.instance() or QApplication([])


class RingTest(unittest.TestCase):
    def setUp(self):
        self.ring = RadialSpectrumWidget()

    def play(self, level, seconds):
        self.ring.set_level(level)
        for _ in range(round(seconds / 0.03)):
            more = self.ring.step(0.03)
        return more

    def test_every_state_can_be_drawn(self):
        for state in ("STANDBY", "LISTENING", "THINKING", "LOOKING", "SPEAKING"):
            self.ring.set_state(state)
            self.assertFalse(self.ring.grab().isNull())

    def test_the_bars_follow_the_sound_from_the_top_down(self):
        self.ring.set_state("SPEAKING")
        self.play(1.0, 0.4)
        self.assertGreater(self.ring._bars[0], REST + 30)
        self.assertAlmostEqual(self.ring._bars[-1], REST, 1)

    def test_silence_is_shown_as_silence(self):
        for state in ("STANDBY", "LISTENING", "SPEAKING"):
            self.ring.set_state(state)
            self.play(0.8, 0.5)
            self.assertFalse(self.play(0.0, 3), "still moving")
            self.assertAlmostEqual(max(self.ring._bars), REST, 0)

    def test_it_rests_while_nobody_can_see_it(self):
        self.ring.set_state("THINKING")
        self.ring.show()
        self.moves()
        self.ring.hide()
        QTest.qWait(60)
        seen = self.ring._turn
        QTest.qWait(120)
        self.assertEqual(self.ring._turn, seen)
        self.ring.show()
        self.moves()
        self.ring.close()

    def moves(self):
        before = self.ring._turn
        for _ in range(100):
            QTest.qWait(20)
            if self.ring._turn != before:
                return
        self.fail("the ring stands still")


class FakeAvatar:
    """Notes what the window asks of it."""

    opened = []

    def __init__(self, name, size):
        self.name, self.size, self.moods, self.mouths, self.gestures, self.closed = name, size, [], [], 0, False
        self.opened.append(self)

    def set_mood(self, mood):
        self.moods.append(mood)

    def gesture(self):
        self.gestures += 1

    def look(self, x, y):
        self.towards = x, y

    def frame(self, seconds, mouth):
        self.mouths.append(mouth)
        return np.zeros((self.size, self.size, 4), np.uint8)

    def close(self):
        self.closed = True


class WindowTest(unittest.TestCase):
    """Starts with clean settings, a fake avatar and full motion."""

    def setUp(self):
        for path in settings.DATA_ROOT.glob("settings.json*"):
            path.unlink()
        FakeAvatar.opened.clear()
        for name, value in (("AvatarRenderer", FakeAvatar), ("StillAvatar", FakeAvatar), ("animated", lambda: True)):
            patcher = patch.object(face, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)


class FaceTest(WindowTest):
    def setUp(self):
        super().setUp()
        self.problems = []
        self.face = Face()
        self.face.failed.connect(self.problems.append)
        self.addCleanup(self.face.close)

    def show(self, **changes):
        self.face.apply(settings.update(**changes))
        self.face.resize(400, 400)
        self.face.show()
        for _ in range(100):  # the avatar opens with the first picture
            QTest.qWait(20)
            if FakeAvatar.opened or self.face.currentWidget() is self.face.ring:
                break
        QTest.qWait(100)
        return FakeAvatar.opened[-1] if FakeAvatar.opened else None

    def test_the_avatar_acts_out_what_the_core_reports(self):
        avatar = self.show()
        self.assertEqual((avatar.name, avatar.size), ("haru", 512))
        for event in (("heard", "Hi"), ("mood", "happy"), ("state", "SPEAKING"), ("word", "Hel"), ("word", "lo"),
                      ("level", 0.7)):
            self.face.on_event(*event)
        QTest.qWait(80)
        self.assertEqual((avatar.moods[-1], avatar.gestures, avatar.mouths[-1]), ("happy", 1, 0.7))
        self.face.on_event("answer", "Hello")
        self.face.on_event("word", "And")
        self.assertEqual(avatar.gestures, 2)

    def test_the_users_voice_does_not_move_her_mouth(self):
        avatar = self.show()
        self.face.on_event("state", "LISTENING")
        self.face.on_event("level", 0.9)
        QTest.qWait(80)
        self.assertEqual(set(avatar.mouths), {0.0})

    def test_the_picture_fits_the_screen_and_the_old_one_is_closed(self):
        first = self.show()
        self.face.resize(900, 900)
        QTest.qWait(80)
        self.assertEqual((FakeAvatar.opened[-1].size, first.closed), (768, True))

    def test_the_ring_takes_over_and_says_why(self):
        with patch.object(face, "AvatarRenderer", side_effect=AvatarError("Haru is not downloaded yet.")) as opening:
            self.show()
            self.show(username="Asha")
        self.assertIs(self.face.currentWidget(), self.face.ring)
        self.assertEqual(self.problems, ["Haru is not downloaded yet. Until then you see the ring."])
        self.assertEqual(opening.call_count, 1)
        self.face.retry(settings.load())
        self.assertIs(self.face.currentWidget(), self.face.portrait)

    def test_a_driver_that_fails_later_does_not_end_the_program(self):
        avatar = self.show()
        with patch.object(avatar, "frame", side_effect=RuntimeError("lost")):
            QTest.qWait(80)
        self.assertIs(self.face.currentWidget(), self.face.ring)
        self.assertTrue(avatar.closed)

    def test_the_ascii_face_uses_whole_pixels_of_the_screen(self):
        for theme_name in ("dark", "light"):
            self.show(mode="ascii", theme=theme_name)
            for side in (310, 457, 700):
                self.face.resize(side, side)
                self.face.portrait.step(0.03)
                picture = self.face.portrait._picture
                rows = len(self.face.portrait._codes)
                self.assertEqual((picture.width() % rows, picture.width() == picture.height()), (0, True))
                self.assertTrue(0.8 * side < picture.width() <= side and 24 <= rows <= 46, (side, picture.width()))

    def test_ascii_on_light_is_dark_ink_on_the_window_background(self):
        codes, colors = np.full((2, 4), ord("@"), np.uint8), np.full((2, 4, 3), 255, np.uint8)
        codes[0, 0] = ord(" ")
        for style in ("full", "mono", "none"):
            picture = face.on_light(codes, colors, 12, style)
            self.assertEqual(picture[0, 0].tolist(), [0xF5, 0xF5, 0xF7])
            self.assertLess(picture.min(), 100)

    def test_reduced_motion(self):
        avatar = self.show(motion="reduced")
        self.face.on_event("word", "Hello")
        self.assertEqual((avatar.gestures, hasattr(avatar, "towards")), (0, False))
        self.show(motion="full")
        with patch.object(face, "animated", return_value=False):
            self.assertTrue(face.calm(settings.load()))


class TalkTest(WindowTest):
    def setUp(self):
        super().setUp()
        self.page = TalkPage()
        self.page.apply(settings.update(username="Asha", ai_name="Luna", mode="ring"))
        self.page.resize(820, 520)
        self.page.show()
        self.addCleanup(self.page.close)

    def tell(self, *events):
        for event in events:
            self.page.on_event(*event)

    def test_the_greeting_makes_room_for_the_conversation(self):
        self.assertEqual(self.page.title.text(), "Welcome back, Asha")
        self.assertTrue(self.page.clock.isVisible())
        self.tell(("heard", "नमस्ते"), ("word", " Hel"), ("word", "lo."), ("answer", "Hello."))
        self.assertFalse(self.page.clock.isVisible())
        self.assertEqual(self.page.words.toPlainText(), "नमस्ते\nHello.")

    def test_every_state_has_words(self):
        self.assertEqual(self.page.status.text(), "Luna is waking up")
        self.tell(("state", "LOOKING"))
        self.assertEqual(self.page.status.text(), "Luna is looking at your screen")
        self.assertFalse(self.page.resting)
        self.tell(("state", "STANDBY"))
        self.assertEqual(self.page.status.text(), "Luna is resting. Press Space to talk")
        self.assertTrue(self.page.resting)

    def test_only_the_latest_exchange_is_bright(self):
        self.tell(("heard", "One"), ("word", "First"), ("answer", ""), ("heard", "Two"), ("word", "Second"))
        block, seen = self.page.words.document().begin(), []
        while block.isValid():
            seen.append(block.begin().fragment().charFormat().foreground().color().name().upper())
            block = block.next()
        muted, bright = theme.DARK["muted"], theme.DARK["text"]
        self.assertEqual(seen, [muted, muted, muted, bright])

    def test_new_words_stay_in_view_unless_the_user_scrolled_up(self):
        bar = self.page.words.verticalScrollBar()
        self.tell(("heard", "Tell me a story"), *[("word", "once upon a time ")] * 100)
        self.assertGreater(bar.maximum(), 0)
        self.assertEqual(bar.value(), bar.maximum())
        bar.setValue(10)
        self.tell(("word", "and more " * 50))
        self.assertEqual(bar.value(), 10)
        self.tell(("heard", "Stop"))
        self.assertEqual(bar.value(), bar.maximum())


if __name__ == "__main__":
    unittest.main()
