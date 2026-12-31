"""Makes the README animations by filming the live avatars: python docs/make_animations.py

Download the avatars first: markus-ai setup. The pictures land in docs/images."""

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from PyQt6.QtGui import QGuiApplication

sys.path.insert(0, str(Path(__file__).parents[1]))

from config import FONTS_DIR
from features.ascii_art import to_ascii, to_picture
from features.avatar import AVATARS, AvatarRenderer

IMAGES = Path(__file__).with_name("images")
RATE = 10  # pictures per second
BACK = (13, 17, 23)
LABEL = (0, 245, 212)


def film(name: str, seconds: float, moods=("happy",), talking=True) -> list[np.ndarray]:
    """What the avatar does while it talks, as square RGBA pictures."""
    face, count = AvatarRenderer(name, 384), round(seconds * RATE)
    try:
        for _ in range(RATE):  # it starts from a rest position
            face.frame(1 / RATE, 0)
        pictures = []
        for i in range(count):
            if i % -(-count // len(moods)) == 0:
                face.set_mood(moods[i * len(moods) // count])
            time = i / RATE
            mouth = abs(np.sin(time * 9)) * (0.6 + 0.4 * np.sin(time * 2.3)) if talking and i < count - 4 else 0
            pictures.append(face.frame(1 / RATE, float(mouth)).copy())
        return pictures
    finally:
        face.close()


def pixels(rgba: np.ndarray, grid=72, zoom=4) -> Image.Image:
    """The picture as pixel art on the README's dark background."""
    small = Image.fromarray(rgba).resize((grid, grid), Image.Resampling.BOX)
    solid = small.getchannel("A").point(lambda a: 255 * (a > 110))
    flat = Image.new("RGB", small.size, BACK)
    flat.paste(small.convert("RGB"), mask=solid)
    return flat.resize((grid * zoom, grid * zoom), Image.Resampling.NEAREST)


def beside(pictures: list, labels: list) -> Image.Image:
    font = ImageFont.truetype(str(next(Path(FONTS_DIR).glob("*.ttf"))), 16)
    width, height = pictures[0].size
    row = Image.new("RGB", (width * len(pictures), height + 30), BACK)
    for i, (picture, label) in enumerate(zip(pictures, labels)):
        row.paste(picture, (i * width, 0))
        ImageDraw.Draw(row).text(((i + 0.5) * width, height + 14), label, LABEL, font, "mm")
    return row


def save(name: str, frames: list) -> None:
    IMAGES.mkdir(exist_ok=True)
    palette = beside(frames[::5], [""] * len(frames[::5])).quantize(48, dither=Image.Dither.NONE)
    frames = [frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in frames]
    file = IMAGES / f"{name}.gif"
    frames[0].save(file, save_all=True, append_images=frames[1:], duration=1000 // RATE, loop=0, optimize=True)
    print(file.name, f"{file.stat().st_size / 1024:.0f} KB")


def main() -> None:
    app = QGuiApplication(sys.argv[:1])  # the avatar draws with its OpenGL
    films = {name: film(name, 4) for name in AVATARS}
    save("talking", [pixels(picture, zoom=5) for picture in films["haru"]])
    save("avatars", [beside([pixels(films[name][i], 56, 4) for name in films], [AVATARS[name].title for name in films])
                     for i in range(4 * RATE)])
    moods = list(AVATARS["haru"].moods)
    whole = film("haru", 2 * len(moods), moods, talking=False)
    save("moods", [beside([pixels(whole[m * 2 * RATE + i], 48, 4) for m in range(len(moods))][:6], moods)
                   for i in range(8, 2 * RATE)])
    codes, frames = None, []
    for picture in films["mao"]:
        codes, colors = to_ascii(picture, 34, codes)
        frames.append(Image.fromarray(to_picture(codes, colors, 14, "full")))
    save("ascii", frames)
    app.quit()


if __name__ == "__main__":
    main()
