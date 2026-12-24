import re
import unittest

import numpy as np
from PIL import Image, ImageDraw

import settings
from features.ascii_art import ACCENT, PLAIN, to_ansi, to_ascii, to_picture


def face(mouth=0, eyes=True):
    """A drawn face: dark hair with a darker strand, skin, blue eyes and a red mouth that is open by some pixels."""
    picture = Image.new("RGBA", (512, 512))
    draw = ImageDraw.Draw(picture)
    draw.ellipse((90, 30, 420, 420), (110, 100, 120))
    draw.line((255, 35, 255, 150), (40, 30, 50), 5)
    draw.ellipse((140, 150, 370, 460), (253, 240, 230))
    for x in (200, 310):
        if eyes:
            draw.ellipse((x - 24, 250, x + 24, 305), (30, 80, 160))
        else:
            draw.line((x - 26, 280, x + 26, 280), (70, 30, 30), 4)
    draw.line((225, 390, 285, 390), (90, 40, 40), 3)
    if mouth:
        draw.ellipse((220, 385, 290, 385 + mouth), (200, 90, 90))
    return np.array(picture)


def part(codes, box):
    """The characters inside a box given in pixels of the drawn face."""
    left, top, right, bottom = (np.array(box) * len(codes) / 512 * (2, 1, 2, 1)).round().astype(int)
    return codes[top:bottom, left:right]


def ink(codes):
    """How many characters are heavy ones."""
    return np.isin(codes, list(b"coxwmHMW#%@*")).sum()


MOUTH, EYE, HAIR, STRAND, SKIN = ((215, 375, 295, 440), (170, 245, 230, 310), (180, 80, 240, 140), (245, 80, 265, 140),
                                  (210, 320, 300, 370))
ROWS = (20, 24, 30, 46)


class AsciiTest(unittest.TestCase):
    def codes(self, *picture, rows=24, **last):
        return to_ascii(face(*picture), rows, **last)[0]

    def test_only_printable_characters_in_the_right_shape(self):
        for rows in (1, 2, *ROWS):
            codes = self.codes(rows=rows)
            self.assertEqual((codes.shape, codes.dtype), ((rows, 2 * rows), np.uint8))
            self.assertTrue(((codes >= 32) & (codes < 127)).all())

    def test_ink_goes_to_dark_things(self):
        for rows in ROWS:
            codes = self.codes(rows=rows)
            self.assertTrue((part(codes, SKIN) == 32).all())
            self.assertTrue((part(codes, HAIR) != 32).all())
            self.assertTrue((part(codes, (0, 0, 60, 512)) == 32).all())

    def test_strands_show_inside_the_hair(self):
        for rows in ROWS:
            codes = self.codes(rows=rows)
            self.assertFalse(set(part(codes, STRAND).ravel()) <= set(part(codes, HAIR).ravel()))

    def test_an_empty_picture(self):
        self.assertTrue((to_ascii(np.zeros((64, 64, 4), np.uint8), 20)[0] == 32).all())

    def test_characters_stay_when_the_picture_barely_changes(self):
        random, picture = np.random.default_rng(1), face(20)
        last = to_ascii(picture, 30)[0]
        for _ in range(5):
            noise = np.clip(picture[..., :3] + random.integers(-1, 2, (512, 512, 1)), 0, 255).astype(np.uint8)
            codes = to_ascii(np.dstack((noise, picture[..., 3])), 30, last)[0]
            self.assertTrue((codes == last).all())

    def test_a_kept_frame_does_not_hide_a_change(self):
        shut, wide = self.codes(), self.codes(50)
        self.assertGreater(ink(part(self.codes(50, previous=shut), MOUTH)), ink(part(shut, MOUTH)))
        self.assertEqual(ink(part(self.codes(previous=wide), MOUTH)), ink(part(shut, MOUTH)))
        self.assertTrue((self.codes(rows=20, previous=shut) == self.codes(rows=20)).all())

    def test_open_and_closed_can_be_told_apart(self):
        for rows in ROWS:
            with self.subTest(rows=rows):
                shut, wide = part(self.codes(rows=rows), MOUTH), part(self.codes(50, rows=rows), MOUTH)
                self.assertTrue((shut != 32).any())
                self.assertGreaterEqual(ink(wide), ink(shut) + 5)
                asleep, awake = part(self.codes(0, False, rows=rows), EYE), part(self.codes(rows=rows), EYE)
                self.assertTrue((asleep != 32).any())
                self.assertGreaterEqual(ink(awake), ink(asleep) + 3)

    def test_a_mouth_as_bright_as_the_skin(self):
        picture = np.full((512, 512, 4), (200, 180, 170, 255), np.uint8)
        picture[230:280, 210:300, :3] = 255, 160, 119  # the same brightness, by the usual formula
        self.assertGreater(ink(to_ascii(picture, 24)[0][11:13, 20:28]), 10)

    def test_colors_come_from_the_picture(self):
        codes, colors = to_ascii(face(50), 30)
        self.assertEqual((colors.shape, colors.dtype), ((30, 60, 3), np.uint8))
        red, green, blue = colors[24, 29].tolist()  # the mouth
        self.assertGreater(red, green + 60)
        self.assertGreater(red, blue + 60)
        red, green, blue = colors[16, 23].tolist()  # an eye
        self.assertGreater(blue, red + 60)
        self.assertGreaterEqual(colors[codes != 32].max(1).min(), 120)  # readable on a dark screen

    def test_the_setting(self):
        self.assertEqual(settings.SETTINGS["ascii_color"].choices, ("full", "mono", "none"))


class AnsiTest(unittest.TestCase):
    def test_the_text_is_the_picture(self):
        codes, colors = to_ascii(face(50), 24)
        plain = [bytes(row).decode() for row in codes]
        self.assertEqual(to_ansi(codes, colors, "none"), plain)
        for style in ("full", "mono"):
            lines = to_ansi(codes, colors, style)
            self.assertEqual([re.sub(r"\x1b\[[\d;]*m", "", line) for line in lines], plain)
            for line in lines:
                self.assertTrue(line.endswith("\x1b[0m"))
                self.assertRegex(line, r"\A[\x1b -~]*\Z")

    def test_equal_colors_share_one_code(self):
        codes = np.frombuffer(b"ab  c d", np.uint8)[None]
        red, blue, unseen = (200, 0, 0), (0, 0, 200), (0, 99, 0)
        colors = np.array([[red, (201, 1, 1), unseen, unseen, (202, 2, 2), unseen, blue]], np.uint8)
        self.assertEqual(to_ansi(codes, colors, "full"), ["\x1b[38;2;200;8;8mab  c \x1b[38;2;8;8;200md\x1b[0m"])
        bright = np.full((1, 7, 3), 255, np.uint8)
        self.assertEqual(to_ansi(codes, bright, "mono"), to_ansi(codes, bright // 255 * np.uint8(ACCENT), "full"))


class PictureTest(unittest.TestCase):
    def test_characters_are_drawn_in_their_cells(self):
        codes, colors = np.array([[32, 64]], np.uint8), np.array([[(9, 9, 9), (250, 0, 0)]], np.uint8)
        picture = to_picture(codes, colors, 20, "full")
        self.assertEqual((picture.shape, picture.dtype), ((20, 20, 3), np.uint8))
        self.assertFalse(picture[:, :10].any())
        self.assertGreater(picture[:, 10:, 0].max(), 200)
        self.assertFalse(picture[..., 1:].any())

    def test_styles(self):
        codes, colors = np.full((2, 4), 64, np.uint8), np.full((2, 4, 3), (200, 90, 90), np.uint8)
        for style, color in (("mono", ACCENT), ("none", PLAIN)):
            brightest = to_picture(codes, colors, 16, style).max((0, 1))
            self.assertTrue((np.abs(brightest / brightest.max() - np.array(color) / max(color)) < 0.02).all())
