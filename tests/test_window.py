import os
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt6.QtWidgets import QApplication

from ui.ring import RadialSpectrumWidget

qt = QApplication.instance() or QApplication([])


class RingTest(unittest.TestCase):
    def test_every_state_can_be_drawn(self):
        ring = RadialSpectrumWidget()
        for state in ("STANDBY", "LISTENING", "THINKING", "LOOKING", "SPEAKING"):
            ring.set_state(state)
            self.assertFalse(ring.grab().isNull())


if __name__ == "__main__":
    unittest.main()
