import os
import sys
import threading
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

from ui import job
from ui.job import Job

qt = QApplication.instance() or QApplication([])


class JobTest(unittest.TestCase):
    def finish(self):
        for _ in range(100):
            if not job._running:
                return
            QTest.qWait(20)
        self.fail("a job did not end within two seconds")

    def test_the_result_arrives_in_the_thread_of_the_window(self):
        owner, seen = QWidget(), []
        Job(owner, threading.current_thread, lambda worker: seen.extend((worker, threading.current_thread())), self.fail)
        self.finish()
        self.assertIsNot(seen[0], threading.main_thread())
        self.assertIs(seen[1], threading.main_thread())

    def test_a_failure_arrives_as_a_sentence(self):
        def work():
            raise OSError("No space left.")

        owner, seen = QWidget(), []
        Job(owner, work, self.fail, seen.append)
        self.finish()
        self.assertEqual(seen, ["No space left."])

    def test_an_owner_can_go_away_at_any_moment(self):
        self.addCleanup(sys.setswitchinterval, sys.getswitchinterval())
        sys.setswitchinterval(1e-6)  # the threads meet at every possible moment
        for _ in range(1000):  # a job that was deleted with its owner ended the whole program here
            owner = QWidget()
            Job(owner, lambda: None, lambda _, owner=owner: owner.deleteLater(), self.fail)
            Job(owner, lambda: None, lambda _, owner=owner: owner.isVisible(), self.fail)
            qt.processEvents()
        self.finish()


if __name__ == "__main__":
    unittest.main()
