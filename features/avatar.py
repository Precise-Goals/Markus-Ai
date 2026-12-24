"""The talking avatar: a live Live2D character, downloaded from its maker and drawn off screen."""

import contextlib
import hashlib
import io
import json
import math
import os
import random
import re
import shutil
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import numpy as np
from PIL import Image
from PyQt6.QtGui import QGuiApplication, QImage, QOffscreenSurface, QOpenGLContext
from PyQt6.QtOpenGL import QOpenGLFramebufferObject, QOpenGLVersionFunctionsFactory, QOpenGLVersionProfile

from Core.downloads import DownloadError, fetch
from settings import DATA_ROOT, _patiently

SOURCE = ("https://raw.githubusercontent.com/Live2D/CubismWebSamples/"
          "b1de66b0b1f1cb881d95fb6158622aeb6a2827bd/Samples/Resources")
TERMS = ("The avatars belong to Live2D Inc. and come straight from its public samples. By downloading one, "
         "you accept Live2D's terms: https://www.live2d.com/eula/live2d-sample-model-terms_en.html")
NOTICE = ("This content uses sample data owned and copyrighted by Live2D Inc. The sample data are "
          "utilized in accordance with terms and conditions set by Live2D Inc. This content itself "
          "is created at the author's sole discretion.")


class AvatarError(Exception):
    """The avatar cannot be shown. The message is a sentence for the user."""


class Avatar(NamedTuple):
    title: str
    gender: str
    face: tuple[float, float]  # the part of the figure to show: 0 is its top, 1 its lowest point
    moods: dict[str, str]  # its own expression for each mood; a missing mood looks neutral
    gestures: tuple[int, ...]  # its "TapBody" motions that suit talking; others hide the mouth or play effects
    size: int  # bytes to download
    moc: str  # SHA-256 of the model: the renderer ends the whole program when it reads a damaged one


# Only these four: Live2D's licence does not allow a program that loads any avatar.
AVATARS = {
    "haru": Avatar(
        "Haru", "female", face=(-0.02, 0.19),
        moods={"neutral": "F01", "happy": "F05", "sad": "F04", "surprised": "F06", "angry": "F03", "shy": "F07"},
        gestures=(1, 3),
        size=3240552, moc="aa59f7a3dc3b30b23b5f10afd9192ed755e4d01dc9a12442d99b972a418e2543"),
    "mao": Avatar(
        "Mao", "female", face=(0.055, 0.26),  # without most of the hat
        moods={"neutral": "exp_01", "happy": "exp_02", "sad": "exp_05", "surprised": "exp_07", "angry": "exp_08",
               "shy": "exp_06"},
        gestures=(0, 2),
        size=4321713, moc="ad5195b39e35e0da8ba0c825ad9cc2d60571502007f6f7d4f00963b768bb90d8"),
    "ren": Avatar(
        "Ren", "male", face=(-0.02, 0.19),
        moods={"neutral": "exp_01", "happy": "exp_02", "sad": "exp_04", "angry": "exp_05"},
        gestures=(),
        size=2530402, moc="a9ccf7d6b2f4f16c8b13da29b9b4f34dc865ba9c8ad88a0388530e7f2d6cc533"),
    "wanko": Avatar(
        "Wanko", "neutral", face=(-0.06, 0.78),
        moods={},
        gestures=(0, 1),
        size=717989, moc="ae474fc8f67aa7491ed39d76cfbeadf22bed1b40a7d57a7ed5fefe35107e83ad"),
}


def pick(s: dict) -> str:
    """The avatar the user chose, or the first one that fits the assistant's gender."""
    if s["avatar"] != "auto":
        return s["avatar"]
    return next(name for name, avatar in AVATARS.items() if avatar.gender == s["gender"])


def _manifest(folder: Path, name: str) -> Path:
    return folder / f"{AVATARS[name].title}.model3.json"


def _files(manifest: Path) -> list[str]:
    """Every file its maker lists for an avatar, except the sounds. ValueError if the list is unusable."""
    try:
        listed = json.loads(manifest.read_text("utf-8"))["FileReferences"]
        files = [listed["Moc"], *listed["Textures"]]
        files += [listed[kind] for kind in ("Physics", "Pose", "UserData", "DisplayInfo") if kind in listed]
        files += [expression["File"] for expression in listed.get("Expressions", [])]
        files += [motion["File"] for group in listed["Motions"].values() for motion in group]
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError("not a list of files") from e
    name = r"[\w-]+(\.[\w-]+)*"  # so no "..", drive letter or backslash can lead out of the avatar's folder
    if not all(isinstance(file, str) and re.fullmatch(f"{name}(/{name})*", file, re.ASCII) for file in files):
        raise ValueError("a file outside the avatar's folder")
    return files


def installed(name: str) -> bool:
    folder = DATA_ROOT / "avatars" / name
    try:
        return all((folder / file).is_file() for file in _files(_manifest(folder, name)))
    except (OSError, ValueError):
        return False


def download(name: str, on_progress=lambda done, total: None, cancelled=lambda: False) -> None:
    """Fetch a fresh copy of the avatar from Live2D. Raises DownloadError.

    "<name>.part" holds an unfinished download, and the next call continues it."""
    avatar, folder, done = AVATARS[name], DATA_ROOT / "avatars" / name, 0
    part = folder.with_name(f"{name}.part")
    manifest = _manifest(part, name)

    def get(file: str):
        nonlocal done
        fetch(f"{SOURCE}/{avatar.title}/{file}", part / file, sha256=avatar.moc if file.endswith(".moc3") else "",
              on_progress=lambda now, _: on_progress(done + now, avatar.size), cancelled=cancelled)
        done += (part / file).stat().st_size

    get(manifest.name)
    try:
        for file in _files(manifest):
            get(file)
        if done != avatar.size:
            raise ValueError("not the files this version knows")
        if folder.exists():
            shutil.rmtree(folder)
        _patiently(lambda: os.replace(part, folder))
    except ValueError as e:
        shutil.rmtree(part, ignore_errors=True)
        raise DownloadError(f"{avatar.title} arrived damaged, so it was deleted. Try again.") from e
    except OSError as e:
        raise DownloadError(f"Markus cannot save {avatar.title} in {folder.parent} ({e.strerror}). Close other "
                            "programs that use this folder, then try again.") from e
    on_progress(avatar.size, avatar.size)


@contextlib.contextmanager
def _silence():
    """Hide what native code prints, which sys.stdout never sees."""
    saved = []
    with open(os.devnull, "w") as nowhere, contextlib.redirect_stdout(io.StringIO()):
        for stream in (1, 2):
            with contextlib.suppress(OSError):  # a window without a console has no such stream
                saved.append((os.dup(stream), stream))
                os.dup2(nowhere.fileno(), stream)
        try:
            yield
        finally:
            for copy, stream in saved:
                os.dup2(copy, stream)
                os.close(copy)


@lru_cache(maxsize=1)
def _opengl() -> tuple:
    """Live2D and the OpenGL context it draws with. It supports only one, so all avatars share it."""
    if QGuiApplication.instance() is None:
        raise AvatarError("The avatar can only be drawn while the program's window system is running.")
    with _silence():
        import live2d
        live2d.enableLog(False)
    context, surface, version = QOpenGLContext(), QOffscreenSurface(), QOpenGLVersionProfile()
    version.setVersion(2, 0)
    try:
        if not context.create():
            raise RuntimeError("no context")
        surface.setFormat(context.format())
        surface.create()
        if not context.makeCurrent(surface):
            raise RuntimeError("no surface")
        gl = QOpenGLVersionFunctionsFactory.get(version, context)
        if gl is None:
            raise RuntimeError("older than OpenGL 2.0")
        live2d.init()
        live2d.glInit()
    except (RuntimeError, TypeError) as e:
        raise AvatarError("Markus cannot draw the avatar because OpenGL did not start. "
                          "Update the graphics driver, then restart Markus.") from e
    return live2d, context, surface, gl


def _view(silent: np.ndarray, speaking: np.ndarray, face: tuple[float, float]) -> tuple[float, float, float]:
    """Zoom and offsets (-1..1, up is positive) that fill a picture of the whole figure with its face.

    Only the mouth differs between the two pictures, which shows where the middle of the face is:
    hair, hats and arms would mislead the outline."""
    size = len(silent)
    rows = np.flatnonzero((silent[..., 3] > 20).any(1))
    moved = np.abs(speaking.astype(int) - silent).sum((0, 2))
    if not rows.size or not moved.any():
        raise ValueError("nothing to see")
    top, height = rows[0] + np.ptp(rows) * face[0], np.ptp(rows) * (face[1] - face[0])
    middle = np.average(np.arange(size) + 0.5, weights=moved)
    zoom = size / height
    return zoom, zoom * (1 - 2 * middle / size), 1 - zoom * (1 - 2 * top / size)


def _ease(spring: np.ndarray, target, pull: float, seconds: float):
    """Move spring[0] towards target like a spring that never overshoots, at any frame rate.
    spring[1] is its speed."""
    away = spring[0] - target
    push, fade = spring[1] + pull * away, math.exp(-pull * seconds)
    spring[1] = (spring[1] - pull * push * seconds) * fade
    spring[0] = target + (away + push * seconds) * fade


class AvatarRenderer:
    """A live avatar that blinks, breathes, speaks, looks around and shows moods.

    Create, use and close every renderer in the same thread, while a QGuiApplication exists."""

    def __init__(self, name: str, size: int):
        self._avatar = avatar = AVATARS[name]
        folder = DATA_ROOT / "avatars" / name
        if not installed(name):
            raise AvatarError(f"{avatar.title} is not downloaded yet. Download the avatar first.")
        damaged = f"{avatar.title}'s files are damaged. Download the avatar again."
        try:
            for file in _files(_manifest(folder, name)):
                if file.endswith(".moc3") and hashlib.sha256((folder / file).read_bytes()).hexdigest() != avatar.moc:
                    raise ValueError("changed model")
                if file.endswith(".png"):
                    with Image.open(folder / file) as texture:
                        texture.verify()
        except (OSError, ValueError, SyntaxError) as e:  # Pillow reports a broken PNG as a SyntaxError
            raise AvatarError(damaged) from e
        self._live2d, self._context, self._surface, self._gl = _opengl()
        self._context.makeCurrent(self._surface)
        self._size = size
        self._canvas = QOpenGLFramebufferObject(size, size, QOpenGLFramebufferObject.Attachment.CombinedDepthStencil)
        self._model = self._live2d.Model()
        try:
            self._model.LoadModelJson(str(_manifest(folder, name)))
            self._model.Resize(size, size)
            groups = json.loads(_manifest(folder, name).read_text("utf-8"))["Groups"]
            self._lips = next(group["Ids"] for group in groups if group["Name"] == "LipSync")
            zoom, x, y = _view(self._draw(0), self._draw(1), avatar.face)
        except (ValueError, KeyError, StopIteration, RuntimeError) as e:
            self.close()
            raise AvatarError(damaged) from e
        self._model.SetScale(zoom)
        self._model.SetOffset(x, y)
        self._old_names = "PARAM_ANGLE_X" in self._model.GetParamIds()
        self._target, self._mouth = np.zeros(2), np.zeros(2)
        self._eyes, self._head = np.zeros((2, 2)), np.zeros((2, 2))

    def set_mood(self, mood: str) -> None:
        moods = self._avatar.moods
        if moods:
            # A happy face closes its eyes. After four seconds she smiles on with open eyes.
            self._model.SetExpression(moods["neutral"])
            self._model.SetExpression(moods.get(mood, moods["neutral"]), 4000 if mood == "happy" else -1)

    def gesture(self) -> None:
        """Move the hands and the head, or nod if none of the avatar's own motions suits talking."""
        if self._avatar.gestures:
            self._model.StartMotion("TapBody", random.choice(self._avatar.gestures), 2)
        else:
            self._head[1, 1] -= 12

    def look(self, x: float, y: float) -> None:
        """Turn towards a point: -1 is far left or down, 1 far right or up, (0, 0) straight ahead."""
        self._target = np.clip((x, y), -1, 1)

    def frame(self, seconds: float, mouth: float) -> np.ndarray:
        """Move on by this much time and draw: (size, size, 4) bytes of red, green, blue and opacity.
        mouth is how loud the voice is, 0 to 1."""
        seconds = min(max(seconds, 0.0), 0.1)  # after a pause, go on instead of jumping
        model = self._model
        model.LoadParameters()
        if model.IsMotionFinished():
            model.StartRandomMotion("Idle", 1)
        model.UpdateMotion(seconds)
        model.SaveParameters()
        model.UpdateBlink(seconds)  # some idle motions never blink, others doze off
        model.UpdateExpression(seconds)
        model.UpdateBreath(seconds)
        self._turn(seconds)
        model.UpdatePhysics(seconds)  # hair and clothes follow the head
        model.UpdatePose(seconds)
        _ease(self._mouth, min(max(mouth, 0.0), 1.0), 40, seconds)  # follows syllables, but does not flutter
        return self._draw(self._mouth[0])

    def _turn(self, seconds: float):
        """The eyes arrive first and the head follows."""
        _ease(self._eyes, self._target, 16, seconds)
        _ease(self._head, self._target, 6, seconds)
        (eye_x, eye_y), (x, y) = self._eyes[0], self._head[0]
        for name, value in (("ParamEyeBallX", eye_x), ("ParamEyeBallY", eye_y), ("ParamAngleX", 20 * x),
                            ("ParamAngleY", 20 * y), ("ParamAngleZ", -20 * x * y), ("ParamBodyAngleX", 5 * x)):
            if self._old_names:  # Wanko was made for Cubism 2, which says PARAM_ANGLE_X
                name = re.sub(r"(?<=[a-z])(?=[A-Z])", "_", name).upper()
            self._model.AddParamById(name, float(value))

    def _draw(self, mouth: float) -> np.ndarray:
        self._context.makeCurrent(self._surface)
        self._canvas.bind()
        self._gl.glViewport(0, 0, self._size, self._size)
        for name in self._lips:  # after everything else, so no expression or motion holds the mouth open
            self._model.SetParamById(name, float(mouth))
        self._live2d.clearBuffer(0, 0, 0, 0)
        self._model.Draw()
        picture = self._canvas.toImage().convertToFormat(QImage.Format.Format_RGBA8888)
        pixels = picture.constBits()
        pixels.setsize(picture.sizeInBytes())
        return np.frombuffer(pixels, np.uint8).reshape(self._size, self._size, 4).copy()

    def close(self) -> None:
        """Free the memory. The renderer cannot be used afterwards."""
        if self._model:
            self._context.makeCurrent(self._surface)
            self._model.DestroyRenderer()
            self._model = self._canvas = None
