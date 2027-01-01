import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import numpy as np
from PyQt6.QtCore import QPoint, QPointF, Qt
from PyQt6.QtGui import QWheelEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QAbstractButton, QApplication, QFileDialog, QLineEdit, QListWidget, QPushButton

import app
import markus_core
import settings
from Core.downloads import DownloadError
from features import apps as app_finder
from features.apps import App
from features.avatar import AVATARS, AvatarError
from ui import avatar_offer, face, memory_section, models_section, theme, welcome
from ui.downloads import DownloadPanel, Part
from ui.face import Face
from ui.fields import Choice, Field, Line, Notes, Segments
from ui.ring import REST, RadialSpectrumWidget
from ui.settings_page import PERSONAS, SettingsPage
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


def wait(test, until):
    for _ in range(100):
        if until():
            return
        QTest.qWait(20)
    test.fail("this did not happen within two seconds")


class WindowTest(unittest.TestCase):
    """Starts with clean settings, a fake avatar and full motion."""

    def setUp(self):
        for path in settings.DATA_ROOT.glob("settings.json*"):
            settings._patiently(path.unlink)  # the window of the last test may be reading it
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
        self.assertEqual(self.problems, ["Haru is not on this computer yet. Download it in the settings, under Persona. "
                                         "Until then you see the ring."])
        self.assertEqual(opening.call_count, 1)
        with patch.object(face, "installed", return_value=True):
            self.face.apply(settings.load())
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
        self.assertEqual(self.page.status.text(), "Luna is resting")
        self.assertTrue(self.page.resting and self.page.wake.isVisible())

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


class FieldTest(WindowTest):
    def field(self, key, **options):
        field = Field(key, "Her name", **options)
        field.show_value(settings.load()[key])
        field.show()
        self.addCleanup(field.close)
        return field

    def test_the_control_fits_the_values(self):
        for key, kind in (("theme", Segments), ("memory", Segments), ("persona", Choice), ("ai_name", Line),
                          ("persona_notes", Notes)):
            self.assertIs(type(self.field(key).control), kind, key)

    def test_a_choice_is_saved_at_once(self):
        field, saved = self.field("theme"), []
        field.saved.connect(saved.append)
        field.control._buttons["light"].click()
        self.assertEqual((settings.load()["theme"], saved[0]["theme"]), ("light", "light"))

    def test_text_is_saved_when_the_user_is_done(self):
        field = self.field("ai_name")
        QTest.keyClicks(field.control, " and  Luna ")
        self.assertEqual(settings.load()["ai_name"], "Markus")
        QTest.keyClick(field.control, Qt.Key.Key_Return)
        self.assertEqual((settings.load()["ai_name"], field.control.text()), ("Markus and Luna", "Markus and Luna"))

    def test_what_is_wrong_appears_beside_the_field_and_leaves_with_the_next_key(self):
        field = self.field("ai_name", help="What you call her")
        field.control.clear()
        QTest.keyClick(field.control, Qt.Key.Key_Return)
        self.assertEqual((field.note.text(), field.note.objectName()), ("Her name cannot be empty.", "problem"))
        QTest.keyClicks(field.control, "L")
        self.assertEqual((field.note.text(), field.note.objectName()), ("What you call her", "muted"))
        QTest.keyClick(field.control, Qt.Key.Key_Return)
        self.assertEqual(settings.load()["ai_name"], "L")

    def test_a_full_disk_is_explained(self):
        field = self.field("theme")
        with patch("os.replace", side_effect=OSError(28, "No space left on device")):
            field.control._buttons["light"].click()
        self.assertIn("could not be saved (No space left on device)", field.note.text())

    def test_notes_have_a_limit(self):
        field = self.field("persona_notes")
        field.control.setPlainText("x" * 400)
        self.assertEqual(len(field.control.toPlainText()), 300)

    def test_the_mouse_wheel_changes_nothing(self):
        choice = self.field("persona").control
        turn = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton,
                           Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        qt.sendEvent(choice, turn)
        self.assertEqual(choice.currentData(), "partner")


class SettingsTest(WindowTest):
    def setUp(self):
        super().setUp()
        self.core = MagicMock()
        self.core.vault.return_value = SimpleNamespace(problem="", count=lambda: 12, recent=lambda most: [
            "2026-12-24 09:15:00  User inquired: 'What's up?'. Markus answered: 'All good.'"])
        self.page = SettingsPage(self.core)
        self.page.saved.connect(self.page.apply)
        self.page.apply(settings.load())
        self.page.resize(820, 520)
        self.page.show()
        self.addCleanup(self.page.close)

    def section(self, name):
        section = next(section for section in self.page.sections if section.name == name)
        self.page.names.setCurrentRow(self.page.sections.index(section))
        return section

    def control(self, key):
        return next(field.control for section in self.page.sections for field in section.fields if field.key == key)

    def test_the_preview_follows_the_persona(self):
        QTest.qWait(80)
        self.assertEqual((FakeAvatar.opened[-1].name, FakeAvatar.opened[-1].moods[-1]), ("haru", "happy"))
        self.control("gender")._buttons["male"].click()
        QTest.qWait(80)
        self.assertEqual(FakeAvatar.opened[-1].name, "ren")
        self.page.hide()
        self.assertTrue(FakeAvatar.opened[-1].closed)

    def test_everything_fits_in_the_smallest_window(self):
        long = str(Path(tempfile.gettempdir(), *["a folder"] * 12))
        with patch.object(memory_section, "older_copies", return_value=[long]):
            self.page.apply({**settings.load(), "models_dir": long})
            memory = self.section("Memory")
            wait(self, lambda: memory.erase.isVisible())
            memory._ask()
        for section in self.page.sections:
            self.section(section.name)
            QTest.qWait(20)
            self.assertLessEqual(section.widget().width(), section.viewport().width(), section.name)
        self.assertEqual(self.page.names.verticalScrollBar().maximum(), 0)

    def test_every_persona_is_described(self):
        self.assertEqual(tuple(PERSONAS), settings.SETTINGS["persona"].choices)

    def test_an_avatar_that_is_missing_is_named(self):
        offer = self.section("Persona").offer
        self.assertTrue(offer.isVisible())
        self.assertEqual(offer.panel.button.text(), "Accept and download 3 MB")
        self.assertIn('terms_en.html">live2d.com</a>. This content', offer.terms.text())
        with patch.object(avatar_offer, "installed", return_value=True):
            self.page.apply(settings.load())
        self.assertFalse(offer.isVisible())

    def test_a_sample_plays_and_can_be_stopped(self):
        voice, playing = self.section("Voice"), threading.Event()
        self.core.say.side_effect = lambda text: playing.wait(5)
        voice.sample.click()
        self.assertEqual(voice.sample.text(), "Stop the sample")
        voice.sample.click()
        self.core.hush.assert_called_once_with()
        playing.set()
        wait(self, lambda: voice.sample.text() == "Play a sample")
        self.core.say.assert_called_once_with("Hi, I'm Markus. This is how I sound.")

    def test_a_sample_that_fails_says_why(self):
        voice = self.section("Voice")
        self.core.say.side_effect = RuntimeError("No sound could be played.")
        voice.sample.click()
        wait(self, lambda: voice.note.text() == "No sound could be played.")
        self.assertEqual(voice.sample.text(), "Play a sample")

    def test_facts_can_be_added_changed_and_removed(self):
        facts = self.section("Memory").facts
        for text in ("I like tea", "  I live   in Pune "):
            facts.new.setText(text)
            QTest.keyClick(facts.new, Qt.Key.Key_Return)
        self.assertEqual(settings.load()["facts"], ["I like tea", "I live in Pune"])
        first = facts.edits()[0]
        first.setFocus()
        first.selectAll()
        QTest.keyClicks(first, "I like coffee")
        QTest.keyClick(first, Qt.Key.Key_Return)
        self.assertEqual(settings.load()["facts"], ["I like coffee", "I live in Pune"])
        facts.rows.itemAt(1).widget().findChild(QPushButton).click()
        self.assertEqual((settings.load()["facts"], len(facts.edits())), (["I like coffee"], 1))

    def test_a_changed_fact_keeps_what_the_terminal_added(self):
        settings.update(facts=["One"])
        self.page.apply(settings.load())
        facts = self.section("Memory").facts
        settings.update(facts=["One", "Two from the terminal"])
        facts._change("One", "Uno")
        self.assertEqual(settings.load()["facts"], ["Uno", "Two from the terminal"])

    def test_a_full_list_is_explained(self):
        settings.update(facts=[str(n) for n in range(20)])
        facts = self.section("Memory").facts
        facts.new.setText("one more")
        facts._add()
        self.assertEqual((facts.note.text(), facts.new.text()), ("This list can hold at most 20 entries.", "one more"))

    def test_past_conversations_are_shown_and_erased_only_after_a_question(self):
        memory = self.section("Memory")
        wait(self, lambda: "All good." in memory.recent.text())
        self.assertEqual(memory.recent.text(), "2026-12-24 09:15\nWhat's up?\nAll good.")
        with patch.object(memory_section, "older_copies", return_value=["C:/old/data/chroma_db"]):
            memory.erase.click()
            self.assertIn("Erase all 12 past conversations?", memory.what.text())
            self.assertIn("C:/old/data/chroma_db", memory.what.text())
            QTest.keyClick(memory, Qt.Key.Key_Escape)
            self.assertFalse(memory.question.isVisible())
            self.core.erase.assert_not_called()
            memory.erase.click()
            memory.really.click()
            wait(self, lambda: "are erased" in memory.recent.text())
        self.core.erase.assert_called_once_with()
        self.assertIn("C:/old/data/chroma_db", memory.recent.text())
        self.assertFalse(memory.erase.isVisible())

    def test_a_memory_that_cannot_be_used_says_so(self):
        self.core.vault.side_effect = OSError("locked")
        memory = self.section("Memory")
        wait(self, lambda: "cannot be read now (locked)" in memory.recent.text())

    def test_only_models_that_can_see_are_offered_for_the_screen(self):
        found = {"small": SimpleNamespace(mmproj=None), "gemma": SimpleNamespace(mmproj="eyes.gguf")}
        settings.update(chat_model="gone")
        with patch.object(models_section, "find_models", return_value=found), \
                patch.object(models_section, "missing", return_value=[]):
            self.page.apply(settings.load())
            self.section("Models")
        texts = [[choice.itemText(i) for i in range(choice.count())]
                 for choice in (self.control("chat_model"), self.control("vision_model"))]
        self.assertEqual(texts, [["Standard", "small", "gemma", "gone (moved or deleted)"], ["Standard", "gemma"]])
        self.assertEqual(self.control("chat_model").currentText(), "gone (moved or deleted)")

    def test_a_model_is_added_through_a_file_dialog(self):
        models = self.section("Models")
        with tempfile.TemporaryDirectory() as folder:
            for name, content in (("Mine.gguf", b"GGUF"), ("notes.gguf", b"text")):
                path = Path(folder, name)
                path.write_bytes(content)
                with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
                    models._add()
                if content == b"GGUF":
                    self.assertEqual(models.note.text(), "Added mine. You can choose it above.")
                    self.assertNotEqual(self.control("chat_model").findData("mine"), -1)
                else:
                    self.assertIn("is not a GGUF model", models.note.text())

    def test_the_models_folder_says_that_a_restart_is_needed(self):
        models = self.section("Models")
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(QFileDialog, "getExistingDirectory", return_value=folder):
                models._choose_folder()
            self.assertEqual(settings.load()["models_dir"], folder)
            self.assertIn("Restart Markus", models.folder_note.text())
            self.assertTrue(models.standard.isVisible())
        models.standard.click()
        self.assertEqual(settings.load()["models_dir"], "")

    def apps(self):
        found = [App("Notepad", "notepad"), App("Paint", "paint")]
        patcher = patch.object(app_finder, "_start_apps", found)
        patcher.start()
        self.addCleanup(patcher.stop)
        section = self.section("Apps")
        wait(self, lambda: section.list.count() == 2)
        return section

    def names(self, section):
        return [section.list.item(i).text() for i in range(section.list.count())]

    def test_apps_can_be_found_opened_and_blocked(self):
        section = self.apps()
        section.search.setText("PAI")
        self.assertEqual(self.names(section), ["Paint"])
        self.assertFalse(section.actions.isVisible())
        section.list.setCurrentRow(0)
        self.assertFalse(section.remove.isVisible())
        with patch.object(app_finder, "_start") as start:
            section.open.click()
            wait(self, lambda: section.note.text() == "Opening Paint.")
        start.assert_called_once()
        section.block.click()
        wait(self, lambda: self.names(section) == ["Paint (blocked)"])
        self.assertEqual((settings.load()["blocked_apps"], section.block.text()), (["Paint"], "Allow app"))
        section.block.click()
        wait(self, lambda: self.names(section) == ["Paint"])
        section.search.setText("xyz")
        self.assertEqual(self.names(section), ["No app has this in its name"])
        self.assertIsNone(section._chosen())

    def test_an_app_is_added_and_removed(self):
        section = self.apps()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "game_x64.exe")
            path.touch()
            with patch.object(QFileDialog, "getOpenFileName", return_value=(str(path), "")):
                section.browse.click()
            self.assertEqual(section.new_name.text(), "game_x64")
            section.new_name.setText("My game")
            QTest.keyClick(section.new_name, Qt.Key.Key_Return)
            wait(self, lambda: "My game (added by you)" in self.names(section))
            self.assertEqual(settings.load()["custom_apps"], {"My game": str(path)})
        section.list.setCurrentRow(0)
        section.remove.click()
        wait(self, lambda: self.names(section) == ["Notepad", "Paint"])

    def test_a_list_that_cannot_be_read_is_explained(self):
        with patch.object(app_finder, "list_apps", side_effect=app_finder.AppError("Windows did not give me its list.")):
            section = self.section("Apps")
            wait(self, lambda: section.note.text() == "Windows did not give me its list.")


class DownloadTest(WindowTest):
    def panel(self, *fetches):
        self.left = [Part(f"Part {n}", 3 * 10**9, fetch) for n, fetch in enumerate(fetches, 1)]
        panel = DownloadPanel(lambda: list(self.left))
        panel.refresh()
        panel.show()
        self.addCleanup(panel.close)
        return panel

    def arrive(self, on_progress, cancelled):
        on_progress(1.5 * 10**9, 3 * 10**9)
        self.left.pop(0)

    def test_everything_missing_is_downloaded_in_turn(self):
        panel, ends = self.panel(self.arrive, self.arrive), []
        panel.finished.connect(lambda: ends.append(1))
        self.assertEqual((panel.what.text(), panel.button.text()), ("Part 1, 3.0 GB\nPart 2, 3.0 GB", "Download 6.0 GB"))
        panel.button.click()
        wait(self, lambda: ends)
        self.assertEqual((panel.note.text(), panel.button.isVisible()), ("Everything is downloaded.", False))

    def test_files_that_belong_together_are_listed_once(self):
        parts = [Part("Speech recognition", size, None) for size in (1_600_000_000, 2_000_000)]
        self.assertEqual(DownloadPanel(lambda: parts).what.text(), "Speech recognition, 1.6 GB")

    def test_pause_waits_for_the_download_to_stop_before_it_can_continue(self):
        stopped = threading.Event()

        def slow(on_progress, cancelled):
            on_progress(10**9, 3 * 10**9)
            while not cancelled():
                time.sleep(0.01)
            stopped.wait(5)
            raise DownloadError("Download stopped.")

        panel = self.panel(slow)
        panel.button.click()
        wait(self, lambda: panel.note.text() == "Part 1: 1.0 GB of 3.0 GB")
        self.assertEqual((panel.bar.value(), panel.button.text()), (333, "Pause download"))
        panel.button.click()
        panel.button.click()
        self.assertEqual(panel.button.text(), "Pausing...")
        stopped.set()
        wait(self, lambda: panel.button.text() == "Continue download")
        self.left[0] = self.left[0]._replace(fetch=self.arrive)
        panel.button.click()
        wait(self, lambda: panel.note.text() == "Everything is downloaded.")

    def test_a_failure_is_explained_and_can_be_tried_again(self):
        panel = self.panel(Mock(side_effect=DownloadError("Markus cannot reach example.com.")))
        panel.button.click()
        wait(self, lambda: panel.button.text() == "Try again")
        self.assertEqual((panel.note.text(), panel.note.objectName()), ("Markus cannot reach example.com.", "problem"))


class WelcomeTest(WindowTest):
    """The first start, from an empty computer to the first word."""

    def setUp(self):
        super().setUp()
        self.here, self.models = set(), [SimpleNamespace(title="Chat model", size=3 * 10**9, vision=False)]
        for target, name, value in (
                (markus_core, "MarkusCore", FakeCore), (welcome, "missing", lambda: self.models),
                (models_section, "missing", lambda vision: self.models),
                (models_section, "install", lambda part, **_: self.models.remove(part)),
                (avatar_offer, "download", lambda name, **_: self.here.add(name)),
                *((module, "installed", self.here.__contains__) for module in (welcome, avatar_offer, face))):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def open(self):
        window = app.MarkusWindow()
        window.show()
        self.addCleanup(window.close)
        QTest.qWait(50)
        return window, window.home

    def test_from_an_empty_computer_to_the_first_word(self):
        window, first = self.open()
        self.assertIs(first.steps.currentWidget(), first.name_step)
        self.assertIs(window.focusWidget(), first.name)
        QTest.keyClick(first.name, Qt.Key.Key_Return)
        self.assertIn("Type a name first", first.name_note.text())
        QTest.keyClicks(first.name, "Asha")
        QTest.keyClick(first.name, Qt.Key.Key_Return)

        self.assertIs(first.steps.currentWidget(), first.companion_step)
        self.assertFalse(first.go_on.isVisible(), "an avatar that is not here yet was accepted")
        first.avatars._buttons["ren"].click()
        self.assertEqual((settings.load()["avatar"], settings.load()["gender"]), ("ren", "male"))
        first.offer.panel.button.click()
        wait(self, lambda: first.go_on.isVisible())
        wait(self, lambda: FakeAvatar.opened)
        self.assertEqual((self.here, first.offer.isVisible()), ({"ren"}, False))
        self.assertIsNone(window.core.core, "started without a model")
        first.go_on.click()

        self.assertIs(first.steps.currentWidget(), first.download_step)
        self.assertEqual(first.panel.what.text(), "Chat model, 3.0 GB")
        first.panel.button.click()
        wait(self, lambda: window.pages.currentWidget() is window.talk)
        wait(self, lambda: window.talk.words.toPlainText() == "Hello.")

    def test_every_companion_is_described(self):
        self.assertEqual(set(welcome.ABOUT), set(AVATARS))

    def test_declining_the_terms_leads_to_the_ring(self):
        settings.update(username="Asha")
        window, first = self.open()
        first.offer.panel.buttons.itemAt(1).widget().click()
        self.assertEqual((settings.load()["mode"], self.here), ("ring", set()))
        self.assertIs(first.steps.currentWidget(), first.download_step)
        self.assertFalse(welcome.undecided(settings.load()), "the question would come back at every start")

    def test_only_what_is_missing_is_asked(self):
        settings.update(username="Asha")
        self.here.add("haru")
        self.assertIs(self.open()[1].steps.currentWidget().findChild(DownloadPanel).button.isVisible(), True)
        self.models.clear()
        self.assertFalse(welcome.needed())

    def test_a_download_in_the_settings_counts_too(self):
        settings.update(username="Asha")
        self.here.add("haru")
        window, first = self.open()
        window.toggle_settings()
        self.models.clear()
        window.toggle_settings()
        wait(self, lambda: window.pages.currentWidget() is window.talk)


class FakeCore:
    """Stands in for markus_core.MarkusCore, which needs models and a microphone."""

    made = None

    def __init__(self, on_event):
        FakeCore.made = self
        self.on_event, self.asked, self.over = on_event, [], threading.Event()
        self._turn = threading.Lock()
        self.memory, self.voice, self.ear, self.brain = MagicMock(problem=""), MagicMock(), MagicMock(), MagicMock()

    def start(self):
        self.on_event("state", "STANDBY")
        self.on_event("word", "Hello.")
        self.on_event("answer", "Hello.")
        self.on_event("state", "LISTENING")
        self.over.wait(10)

    def respond(self, text):
        self.asked.append(text)
        self.on_event("heard", text)
        if text == "bye":
            self.on_event("bye", "")

    def shutdown(self):
        self.over.set()


class FrameTest(WindowTest):
    def setUp(self):
        super().setUp()
        for target, name, value in ((markus_core, "MarkusCore", FakeCore),
                                    (app, "needed", lambda: False)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        settings.update(username="Asha", ai_name="Luna")

    def open(self):
        window = app.MarkusWindow()
        window.show()
        self.addCleanup(window.close)
        wait(self, lambda: window.talk.status.text() == "Luna is listening")
        return window

    def test_the_conversation_starts_and_closing_ends_it(self):
        window = self.open()
        self.assertEqual(window.talk.words.toPlainText(), "Hello.")
        wait(self, lambda: FakeAvatar.opened)
        avatar = FakeAvatar.opened[-1]
        started = time.monotonic()
        window.close()
        self.assertLess(time.monotonic() - started, 1)
        self.assertEqual((FakeCore.made.over.is_set(), avatar.closed, window.core.isFinished()), (True, True, True))

    def test_a_core_that_hangs_does_not_keep_the_window_open(self):
        window = self.open()
        with patch.object(FakeCore.made, "shutdown", lambda: time.sleep(5)):
            started = time.monotonic()
            window.close()
        self.assertLess(time.monotonic() - started, 2)
        self.assertTrue(window.core.isRunning())
        FakeCore.made.over.set()
        window.core.wait(2000)

    def test_settings_open_and_close_with_keys(self):
        window = self.open()
        window.activateWindow()
        QTest.keyClick(window, Qt.Key.Key_Comma, Qt.KeyboardModifier.ControlModifier)
        self.assertIs(window.pages.currentWidget(), window.settings_page)
        self.assertIs(window.focusWidget(), window.settings_page.names)
        QTest.keyClick(window.settings_page.names, Qt.Key.Key_Escape)
        self.assertIs(window.pages.currentWidget(), window.talk)

    def test_the_theme_button_is_remembered(self):
        window = self.open()
        window.title_bar.buttons[1].click()
        self.assertEqual(settings.load()["theme"], "light")
        self.assertIn(theme.LIGHT["back"], window.styleSheet())
        self.assertTrue(next(field for field in window.settings_page.sections[0].fields
                             if field.key == "theme").control._buttons["light"].isChecked())

    def test_space_wakes_her_only_when_she_rests(self):
        window = self.open()
        QTest.keyClick(window, Qt.Key.Key_Space)
        FakeCore.made.ear.resume.assert_not_called()
        window.talk.on_event("state", "STANDBY")
        QTest.keyClick(window, Qt.Key.Key_Space)
        FakeCore.made.ear.resume.assert_called_once_with()

    def test_a_typed_message_is_answered(self):
        window = self.open()
        self.assertIsNot(window.focusWidget(), window.talk.input)
        QTest.keyClicks(window, "hi")  # starts typing without a click into the field
        self.assertIs(window.focusWidget(), window.talk.input)
        QTest.keyClicks(window.talk.input, "  there")
        QTest.keyClick(window.talk.input, Qt.Key.Key_Return)
        wait(self, lambda: window.talk.words.toPlainText() == "Hello.\nhi there")
        self.assertEqual((FakeCore.made.asked, window.talk.input.text()), (["hi there"], ""))
        QTest.keyClick(window.talk.input, Qt.Key.Key_Return)
        QTest.qWait(50)
        self.assertEqual(FakeCore.made.asked, ["hi there"], "an empty message was sent")

    def test_space_in_the_message_does_not_wake_her(self):
        window = self.open()
        window.talk.on_event("state", "STANDBY")
        window.talk.input.setFocus()
        QTest.keyClick(window.talk.input, Qt.Key.Key_Space)
        FakeCore.made.ear.resume.assert_not_called()
        QTest.keyClick(window.talk.input, Qt.Key.Key_Escape)
        QTest.keyClick(window, Qt.Key.Key_Space)
        window.talk.wake.click()
        self.assertEqual(FakeCore.made.ear.resume.call_count, 2)

    def test_a_message_waits_for_the_greeting(self):
        greeted = threading.Event()

        def start(core):
            greeted.wait(5)
            core.on_event("answer", "Hello.")
            core.over.wait(10)

        with patch.object(FakeCore, "start", start):
            window = app.MarkusWindow()
            self.addCleanup(window.close)
            window.show()
            window.talk.input.setText("hi")
            window.talk._send()
            QTest.qWait(300)
            self.assertEqual((FakeCore.made.asked, window.talk.input.text(), window.talk.input.isReadOnly()), ([], "hi", True))
            window.talk.on_event("error", "I can't hear you.")
            self.assertEqual(window.talk.input.text(), "hi")
            greeted.set()
            wait(self, lambda: FakeCore.made.asked == ["hi"] and window.talk.input.text() == "")

    def test_a_message_is_kept_when_nobody_can_answer(self):
        with patch.object(markus_core, "MarkusCore", side_effect=OSError("no space left")):
            window = app.MarkusWindow()
            self.addCleanup(window.close)
            window.show()
            wait(self, lambda: window.talk.status.text() == "Luna is not running")
            window.talk.input.setText("hi")
            window.talk._send()
            wait(self, lambda: "Markus is not running" in window.notices.text.text())
        self.assertEqual((window.talk.input.text(), window.talk.input.isReadOnly()), ("hi", False))

    def test_saying_goodbye_closes_the_window(self):
        window = self.open()
        window.core.ask("bye")
        wait(self, lambda: not window.isVisible())
        self.assertTrue(FakeCore.made.over.is_set())

    def test_a_sample_does_not_reach_the_microphone(self):
        window = self.open()
        window.core.say("Hi")
        made = FakeCore.made
        self.assertEqual([call[0] for call in made.ear.method_calls], ["pause", "resume"])
        made.voice.speak.assert_called_once_with("Hi")
        with self.assertRaisesRegex(RuntimeError, "still being prepared"):
            app.CoreThread().say("Hi")

    def test_erasing_also_forgets_the_running_conversation(self):
        window = self.open()
        window.core.erase()
        FakeCore.made.memory.erase.assert_called_once_with()
        FakeCore.made.brain.turns.clear.assert_called_once_with()

    def test_changes_in_the_terminal_arrive_in_the_open_window(self):
        window = self.open()
        for theme_name in ("light", "dark"):  # the second one proves that the replaced file is still watched
            code = f"import settings; settings.update(ai_name='Nova {theme_name}', theme='{theme_name}')"
            subprocess.run([sys.executable, "-c", code], check=True, env={**os.environ, "MARKUS_DATA": str(settings.DATA_ROOT)})
            wait(self, lambda: window.talk.status.text() == f"Nova {theme_name} is listening")
            self.assertIn(getattr(theme, theme_name.upper())["back"], window.styleSheet())

    def test_changes_made_with_an_editor_arrive_too(self):
        window = self.open()
        QTest.qWait(150)
        settings.SETTINGS_FILE.write_text('{"ai_name": "Iris"}', "utf-8")
        wait(self, lambda: window.talk.status.text() == "Iris is listening")

    def test_a_change_elsewhere_does_not_take_away_what_someone_is_typing(self):
        window = self.open()
        window.activateWindow()
        window.toggle_settings()
        window.settings_page.names.setCurrentRow(1)
        name = window.settings_page.sections[1].fields[0].control
        name.setFocus()
        name.selectAll()
        QTest.keyClicks(name, "Sol")
        settings.update(ai_name="Nova", persona="witty")
        wait(self, lambda: window._shown["persona"] == "witty")
        self.assertEqual(name.text(), "Sol")
        QTest.keyClick(name, Qt.Key.Key_Return)
        self.assertEqual((settings.load()["ai_name"], settings.load()["persona"]), ("Sol", "witty"))

    def test_errors_are_shown_until_they_are_dismissed(self):
        window = self.open()
        notices = window.notices
        self.assertFalse(notices.isVisible())
        for problem in ("The engine stopped.", "No sound could be played.", "The engine stopped."):
            FakeCore.made.on_event("error", problem)
        wait(self, lambda: notices.text.text() == "The engine stopped.")
        self.assertEqual(notices.more.text(), "1 more")
        notices.dismiss()
        self.assertEqual((notices.text.text(), notices.more.isVisible()), ("No sound could be played.", False))
        notices.dismiss()
        self.assertFalse(notices.isVisible())

    def test_an_error_does_not_split_the_answer(self):
        window = self.open()
        for event in (("word", "Good"), ("error", "I can't hear you."), ("word", " morning")):
            FakeCore.made.on_event(*event)
        wait(self, lambda: window.talk.words.toPlainText() == "Hello.\nGood morning")

    def test_a_core_that_cannot_start_is_explained(self):
        with patch.object(FakeCore, "start", side_effect=OSError("no space left")):
            window = app.MarkusWindow()
            self.addCleanup(window.close)
            window.show()
            wait(self, lambda: window.talk.status.text() == "Luna is not running")
        self.assertIn("could not start (no space left)", window.notices.text.text())

    def test_without_a_microphone_she_still_answers(self):
        def start(core):  # returns, because there is nothing to listen to
            for event in (("state", "STANDBY"), ("word", "Hello."), ("answer", "Hello."), ("state", "SPEAKING"),
                          ("state", "STANDBY")):
                core.on_event(*event)

        with patch.object(FakeCore, "start", start):
            window = app.MarkusWindow()
            self.addCleanup(window.close)
            window.show()
            wait(self, lambda: window.core.isFinished() and window.talk.status.text() == "Luna is resting")
        FakeCore.made.ear = None
        window.talk.wake.click()
        self.assertIn("You can still type to me", window.notices.text.text())

    def test_an_avatar_that_cannot_be_shown_is_explained_until_it_is_solved(self):
        with patch.object(face, "AvatarRenderer", side_effect=AvatarError("Haru is not installed.")):
            window = self.open()
            wait(self, lambda: "Haru is not on this computer yet." in window.notices.text.text())
        window.notices.dismiss()
        window.apply(settings.load())
        self.assertFalse(window.notices.isVisible(), "a dismissed problem came back")
        window.apply(settings.update(mode="ring"))
        self.assertFalse(window.notices.isVisible())

    def test_a_damaged_settings_file_is_named_until_it_is_repaired(self):
        window = self.open()
        QTest.qWait(150)
        settings.SETTINGS_FILE.write_text("{broken", "utf-8")
        wait(self, lambda: "settings.json is damaged" in window.notices.text.text())
        settings.SETTINGS_FILE.write_text("{}", "utf-8")
        wait(self, lambda: not window.notices.isVisible())

    def test_a_memory_that_cannot_be_used_is_reported_once(self):
        window = self.open()
        FakeCore.made.memory.problem = "I can't use my memory."
        FakeCore.made.on_event("state", "THINKING")
        wait(self, lambda: window.notices.text.text() == "I can't use my memory.")
        window.notices.dismiss()
        FakeCore.made.on_event("state", "LISTENING")
        QTest.qWait(50)
        self.assertFalse(window.notices.isVisible())

    def test_a_theme_that_cannot_be_saved_is_reported(self):
        window = self.open()
        with patch.object(settings, "update", side_effect=PermissionError(13, "Access is denied")):
            window.toggle_theme()
        self.assertIn("could not be saved (Access is denied)", window.notices.text.text())

    def test_every_border_resizes(self):
        window = self.open()
        right, bottom = window.width() - 1, window.height() - 1
        for x, y, edges in ((1, 300, Qt.Edge.LeftEdge), (right, bottom, Qt.Edge.RightEdge | Qt.Edge.BottomEdge),
                            (300, 1, Qt.Edge.TopEdge), (300, 300, Qt.Edge(0))):
            self.assertEqual(window._edges(QPointF(x, y)), edges)

    def test_everything_can_be_named_by_a_screen_reader(self):
        window = self.open()
        for control in window.findChildren(QAbstractButton) + window.findChildren(QLineEdit) + \
                window.findChildren(QListWidget):
            if control.focusPolicy() != Qt.FocusPolicy.NoFocus:
                self.assertTrue(control.accessibleName() or getattr(control, "text", str)(), control)


if __name__ == "__main__":
    unittest.main()
