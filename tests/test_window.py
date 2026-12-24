import os
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from ui.ring import REST, RadialSpectrumWidget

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


if __name__ == "__main__":
    unittest.main()
