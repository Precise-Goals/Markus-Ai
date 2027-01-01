"""Draws a picture with keyboard characters, the way manga uses ink: dark things get the most."""

from functools import lru_cache

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

WIDE, HIGH = 4, 8  # pixels of the picture that each character stands for
CODES = np.array(sorted(b" .'`,:;-_~\"/\\|()<>!=*coxwmHMW#%@"), np.uint8)  # strokes for lines, round ones for areas
ACCENT = (0, 245, 212)  # the color of the ring in the window
PLAIN = (230, 230, 230)


@lru_cache(maxsize=4)
def _glyphs(height: int) -> np.ndarray:
    """A picture of every printable character: (95, height, height / 2), 0 is empty and 1 is ink."""
    big = height * 4
    for file in ("consola.ttf", "cour.ttf"):  # Consolas and Courier New come with Windows
        try:
            font = ImageFont.truetype(file, big)
            font = font.font_variant(size=big * big / 2 / font.getlength("M"))  # as wide as half its height
            break
        except OSError:
            font = ImageFont.load_default(big * 0.8)
    pictures = []
    for code in range(32, 127):
        picture = Image.new("L", (big // 2, big))
        ImageDraw.Draw(picture).text((big // 4, big // 2), chr(code), 255, font, "mm")
        pictures.append(np.asarray(picture.resize((height // 2, height), Image.Resampling.BOX), np.float32) / 255)
    return np.array(pictures)


@lru_cache(maxsize=1)
def _shapes() -> tuple[np.ndarray, np.ndarray]:
    """For each of CODES: how much ink it has, 0 to 1, and how that is spread over its pixels."""
    glyphs = [Image.fromarray((glyph * 255).astype(np.uint8)) for glyph in _glyphs(HIGH)[CODES - 32]]
    soft = [np.asarray(glyph.filter(ImageFilter.GaussianBlur(0.8)), np.float32).ravel() for glyph in glyphs]
    ink = np.mean(soft, 1, keepdims=True)
    return ink / ink.max(), (soft - ink) / ink.max()


def _nearby(dark: Image.Image, seen: Image.Image, reach: float) -> np.ndarray:
    """How dark the visible surroundings of each pixel are, 0 to 1."""
    size, blur = dark.size, ImageFilter.BoxBlur(reach / 4)
    dark, seen = dark.reduce(4), seen.reduce(4)  # it is blurred anyway, and this is much faster
    around = np.asarray(ImageChops.multiply(dark, seen).filter(blur), np.float32)
    around = around / np.maximum(np.asarray(seen.filter(blur), np.float32), 12)
    return np.asarray(Image.fromarray(around).resize(size, Image.Resampling.BILINEAR))


def to_ascii(rgba: np.ndarray, rows: int, previous: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
    """Character codes (rows, 2 * rows) and their colors (rows, 2 * rows, 3) for a square picture.

    Pass the codes of the last frame as previous, so characters do not flicker."""
    columns = 2 * rows
    smooth = Image.Resampling.BOX if len(rgba) > rows * HIGH else Image.Resampling.BILINEAR
    picture = Image.fromarray(rgba).resize((columns * WIDE, rows * HIGH), smooth)
    red, green, blue, seen = picture.split()
    # The weakest channel tells a red mouth or a blue eye from skin that is equally bright.
    light = Image.blend(picture.convert("L"), ImageChops.darker(red, ImageChops.darker(green, blue)), 0.5)
    # Use the full range of ink between the darkest and the lightest 3 percent of what is visible.
    share = np.cumsum(light.histogram(seen.point([0] * 128 + [255] * 128)))
    low, top = np.searchsorted(share, share[-1] * np.array([0.03, 0.97]))
    dark = light.point([round(255 * min(max((top - v) / max(top - low, 25), 0), 1)) for v in range(256)])
    tone, opacity = np.asarray(dark, np.float32) / 255, np.asarray(seen, np.float32) / 255
    # Large dark areas get about half the ink, which leaves room for the lines inside them, such as hair.
    close = _nearby(dark, seen, 4.4)
    line = 2 * (tone - close)
    # Thin lines on a light face, then small dark things such as eyes and an open mouth, get extra ink.
    strong = np.maximum(line, 0) * (3 - 2 * close) + 0.9 * np.maximum(tone - _nearby(dark, seen, 12.8), 0)
    ink = np.clip(0.47 * tone + np.minimum(line, 0) + strong, 0, 1) * opacity

    # Choose the character with the right amount of ink first of all, then with the most similar shape.
    cells = ink.reshape(rows, HIGH, columns, WIDE).transpose(0, 2, 1, 3).reshape(rows * columns, -1)
    amount = cells.mean(1, keepdims=True)
    much, spread = _shapes()
    error = 3 * HIGH * WIDE * (amount - much.T) ** 2 + (spread**2).sum(1) - 2 * (cells - amount) @ spread.T
    if previous is not None and previous.shape == (rows, columns):
        error[np.arange(len(error)), np.searchsorted(CODES, previous.ravel())] -= 1
    codes = CODES[error.argmin(1)].reshape(rows, columns)

    def cell(pixels):
        return pixels.reshape(rows, HIGH // 2, columns, WIDE // 2, -1).sum(3).sum(1)
    half = np.s_[::2, ::2]  # a quarter of the pixels is enough for the colors
    weight = (opacity * (0.05 + ink**2))[half][..., None]
    colors = cell(np.asarray(picture)[half][..., :3] * weight) / (cell(weight) + 1e-6)
    # Dark colors must show on a dark screen. Lines shine brightest, so the face stands out from the hair.
    peak = np.maximum(colors.max(2, keepdims=True), 5)
    shine, force = np.maximum(peak, 140), np.minimum(cell((strong * opacity)[half]) / (HIGH * WIDE / 4) * 2.5, 1)
    return codes, (colors / peak * (shine + (255 - shine) * force)).astype(np.uint8)


def _accent(colors: np.ndarray) -> np.ndarray:
    """The same picture in shades of one color."""
    return (colors.max(2, keepdims=True) / 255 * ACCENT).astype(np.uint8)


def to_ansi(codes: np.ndarray, colors: np.ndarray, style: str) -> list[str]:
    """One text per row for a terminal. Every row ends with the terminal's own color."""
    lines = [row.tobytes().decode("ascii") for row in codes]
    if style == "none":
        return lines
    if style == "mono":
        colors = _accent(colors)
    result = []
    for line, row in zip(lines, (colors // 16 * 16 + 8).tolist()):  # fewer shades need fewer color changes
        text, last = "", None
        for char, color in zip(line, row):
            if char != " " and color != last:
                text += "\x1b[38;2;{};{};{}m".format(*color)
                last = color
            text += char
        result.append(text + "\x1b[0m")
    return result


def to_picture(codes: np.ndarray, colors: np.ndarray, cell: int, style: str) -> np.ndarray:
    """An RGB picture of the characters on black. cell is their height in pixels, twice their width."""
    if style != "full":
        colors = _accent(colors) if style == "mono" else np.full_like(colors, PLAIN)
    ink = (_glyphs(cell)[codes - 32].transpose(0, 2, 1, 3) * 255).astype(np.uint8).reshape(len(codes) * cell, -1)
    ink = Image.fromarray(ink).convert("RGB")
    return np.array(ImageChops.multiply(ink, Image.fromarray(colors).resize(ink.size, Image.Resampling.NEAREST)))
