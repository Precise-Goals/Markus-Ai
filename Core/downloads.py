"""Download what Markus needs, without ever leaving a broken file behind."""

import errno
import hashlib
import msvcrt
import os
import shutil
import time
import zipfile
from contextlib import contextmanager, suppress
from functools import cache
from pathlib import Path
from typing import NamedTuple

import httpx

import settings
from config import MODELS_DIR
from Core.llama_server import STANDARD_CHAT, find_models
from settings import _patiently

BUSY = {408, 416, 429}  # worth another try, like every 5xx
STOPPED = "Download stopped. Start it again to continue where it left off."


class DownloadError(Exception):
    """A file could not be downloaded or added. The message is a sentence for the user."""


class Component(NamedTuple):
    name: str
    title: str
    url: str
    size: int
    sha256: str
    dest: Path  # a folder when the download is a zip
    unzip: bool = False
    vision: bool = False  # optional, for looking at the screen


GEMMA = "https://huggingface.co/ggml-org/gemma-4-E2B-it-GGUF/resolve/2a8538c2e2d4687953a86c422c7c623cfd022880"
WHISPER = ("https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo/resolve/"
           "0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf")

COMPONENTS = (
    Component(
        "llama.cpp", "AI engine (llama.cpp)",
        "https://github.com/ggml-org/llama.cpp/releases/download/b10786/llama-b10786-bin-win-vulkan-x64.zip",
        35208337, "044ee17fb5bf14a9abec2d63c937a104641b60f9064b6cd805a2a72d57935e6a",
        Path(MODELS_DIR, "llama-cpp"), unzip=True,
    ),
    Component(
        "gemma-4-e2b", "Chat model (Gemma 4 E2B)", f"{GEMMA}/gemma-4-E2B-it-Q4_0.gguf",
        2841481184, "8e30dff3ac4c8434c49a7036fa15564bdbb6044e42bf04550bf1a096ad7e6a52",
        Path(MODELS_DIR, "gemma-4-e2b", "gemma-4-E2B-it-Q4_0.gguf"),
    ),
    Component(
        "gemma-4-e2b-eyes", "Eyes for the chat model", f"{GEMMA}/mmproj-gemma-4-E2B-it-Q8_0.gguf",
        557368096, "042cc2561806cd3b5cb5efb25cab76911e3100c43cc09d854904f921924b1429",
        Path(MODELS_DIR, "gemma-4-e2b", "mmproj-gemma-4-E2B-it-Q8_0.gguf"), vision=True,
    ),
    *(Component(f"speech-{file}", "Speech recognition", f"{WHISPER}/{file}", size, sha256,
                Path(MODELS_DIR, "faster-whisper-large-v3-turbo", file))
      for file, size, sha256 in (
          ("config.json", 2263, "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e"),
          ("preprocessor_config.json", 340, "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
          ("tokenizer.json", 2710337, "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
          ("vocabulary.json", 1068114, "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
          ("model.bin", 1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
      )),
)


def missing(vision: bool = False) -> list[Component]:
    """What still has to be downloaded before Markus can listen and answer, or also see.

    The chat model is not needed when a standard one is anywhere in the models
    folder, or when the user chose another one. Any model with eyes can see."""
    models = find_models()
    can_chat = any(name in models for name in (*STANDARD_CHAT, settings.load()["chat_model"]))
    add_eyes = vision and not any(model.mmproj for model in models.values())
    engine, model, eyes, *ears = COMPONENTS
    own = models.get(model.dest.stem.lower())
    needed = []
    if not _unpacked(engine):
        needed.append(engine)
    if not can_chat or (add_eyes and not own):
        needed.append(model)
    if own:  # the engine looks for the eyes beside their model
        eyes = eyes._replace(dest=own.path.with_name(eyes.dest.name))
    if add_eyes and not eyes.dest.exists():
        needed.append(eyes)
    if not speech_model():
        needed += [c for c in ears if not c.dest.exists()]
    return needed


def speech_model() -> Path | None:
    """The folder with a complete speech recognition model: ours, or the one from an older version of Markus."""
    files = [c.dest for c in COMPONENTS if c.name.startswith("speech-")]
    ours = files[0].parent
    old = ours.parent / "models--mobiuslabsgmbh--faster-whisper-large-v3-turbo" / "snapshots"
    for folder in (ours, *old.glob("*")):
        if all((folder / file.name).exists() for file in files):
            return folder
    return None


ENGINE = "llama-server.exe"
STAMP = "markus.sha256"  # beside the engine, says which download it came from


def install(component: Component, on_progress=lambda done, total: None, cancelled=lambda: False) -> None:
    """Download one component and put it where Markus looks for it."""
    _, _, url, size, sha256, dest, zipped, _ = component
    if not zipped:
        fetch(url, dest, size, sha256, on_progress, cancelled)
        if dest.suffix == ".gguf":
            _forget_lost_choice("vision_model" if component.vision else "chat_model")
        return
    archive = dest.with_name(dest.name + ".zip")

    def wait():
        _wait(0.2, cancelled)
        on_progress(_size(archive.with_name(archive.name + ".part")), size)

    with _alone(dest, wait):
        if not _unpacked(component):  # another program may have done it meanwhile
            fetch(url, archive, size, sha256, on_progress, cancelled)
            unzip(archive, dest, sha256)
            _check_engine(dest)
            archive.unlink()


def _forget_lost_choice(key: str):
    """Without a choice the best installed model is used, so one that is gone or cannot see must not stay chosen."""
    chosen = settings.load()[key]
    model = find_models().get(chosen)
    if chosen and not (model and (model.mmproj or key == "chat_model")):
        with _explained(settings.DATA_ROOT):
            settings.update(**{key: ""})


def add_model(path: str) -> str:
    """Remember a GGUF file outside the models folder. Returns the model's name."""
    file = Path(path.strip(' "')).resolve()  # Windows copies a path with quotes
    try:
        with open(file, "rb") as data:
            start = data.read(4)
    except OSError as e:
        raise DownloadError(f"Markus cannot open {file} ({e.strerror}). Check the path, then try again.") from e
    if start != b"GGUF":
        raise DownloadError(f"{file.name} is not a GGUF model. Choose a file that ends in .gguf.")
    name = file.stem.lower()
    if "mmproj" in name:
        raise DownloadError(f"{file.name} is only the part that lets a model see. Keep it in the same folder as its "
                            "model, then add the model.")
    known = find_models().get(name)
    if known and not known.path.samefile(file):
        raise DownloadError(f"There is already another model called {name}. Rename your file, then add it again.")
    if not known:
        try:
            with _explained(settings.DATA_ROOT):
                settings.update(model_files=[*settings.load()["model_files"], str(file)])
        except ValueError as e:  # the path is too long, or there are too many
            raise DownloadError(str(e)) from e
    return name


def _unpacked(component: Component) -> bool:
    """Whether this version of the engine is there. An older version of Markus may have left another one."""
    stamp = component.dest / STAMP
    return (component.dest / ENGINE).exists() and stamp.exists() and stamp.read_bytes() == component.sha256.encode()


def _check_engine(folder: Path):
    if not (folder / ENGINE).exists():
        raise DownloadError(f"{ENGINE} disappeared while it was unpacked. Your antivirus program probably removed "
                            f"it. Allow it there, then try again. It belongs in {folder.with_suffix('')}.")


def fetch(url: str, dest: Path, size: int = 0, sha256: str = "",
          on_progress=lambda done, total: None, cancelled=lambda: False) -> None:
    """Download url to dest, which appears only when it is complete and correct.

    A correct file that is already there is kept. "<dest>.part" holds an unfinished
    download, and the next call continues it. total is 0 while it is unknown.
    """
    part = dest.with_name(dest.name + ".part")

    def wait():
        _wait(0.2, cancelled)
        on_progress(_size(part), size)  # what the other program has so far

    with _alone(dest, wait):
        if dest.exists() and _correct(dest, size, sha256):
            return
        # An old part may be damaged or belong to another version, so that is no reason to give up.
        for continued in (_size(part) > 0, False):
            _check_space(dest.parent, size - _size(part))
            _download(url, part, size, on_progress, cancelled)
            if _correct(part, size, sha256):
                return _patiently(lambda: os.replace(part, dest))
            part.unlink()
            if not continued:
                raise DownloadError(f"{dest.name} arrived damaged, so it was deleted. Try again. If this happens "
                                    "again, update Markus.")


def _download(url: str, part: Path, size: int, on_progress, cancelled):
    """Fill part. Six tries in a row, about ten seconds, may fail without getting any further."""
    failed = most = 0
    while True:
        _wait(min(failed, 2), cancelled)
        try:
            return _receive(url, part, size, on_progress, cancelled)
        except httpx.HTTPError as e:
            code = e.response.status_code if isinstance(e, httpx.HTTPStatusError) else 0
            if code == 416:  # the part is not a beginning of this file
                part.unlink(missing_ok=True)
            failed = 1 if _size(part) > most else failed + 1
            most = max(most, _size(part))
            if failed == 6 or (code and code < 500 and code not in BUSY):
                raise DownloadError(_reason(httpx.URL(url).host, code, e)) from e


def _receive(url: str, part: Path, size: int, on_progress, cancelled):
    done = _size(part)
    if size and done == size:
        return
    # Compressed answers would not match the sizes and positions used here.
    headers = {"Accept-Encoding": "identity", **({"Range": f"bytes={done}-"} if done else {})}
    with _client().stream("GET", url, headers=headers) as answer:
        answer.raise_for_status()
        if answer.status_code != 206:  # the server sends the file from the start
            done = 0
        total = done + int(answer.headers.get("Content-Length", 0))
        # Without a length nobody could tell a complete file from a cut one, or from an endless page.
        if ("Content-Length" not in answer.headers or "Content-Encoding" in answer.headers
                or answer.headers.get("Content-Type", "").startswith("text/html") or (size and total != size)):
            raise DownloadError(f"{answer.url.host} sent a different file than expected. If your internet needs a "
                                "sign-in page, open it in your browser first. Then try again.")
        shown = 0.0
        with open(part, "ab" if done else "wb") as file:
            for block in answer.iter_bytes():
                if cancelled():
                    raise DownloadError(STOPPED)
                file.write(block)
                done += len(block)
                if time.monotonic() - shown > 0.1:
                    shown = time.monotonic()
                    on_progress(done, total)
            file.flush()
            os.fsync(file.fileno())  # a power cut must not leave a complete-looking file with holes
    on_progress(done, total)


def unzip(archive: Path, folder: Path, sha256: str):
    """Make folder hold the engine in the zip. It changes only once everything is unpacked.

    Call this inside _alone. What the user kept in the folder is set aside, not deleted."""
    new = folder.with_name(folder.name + ".new")
    old = folder.with_name(f"{folder.name}.old-{time.time_ns()}")
    if new.exists():  # left by a crash
        shutil.rmtree(new)
    try:
        with zipfile.ZipFile(archive) as files:
            if any(not (new / name).resolve().is_relative_to(new.resolve()) for name in files.namelist()):
                raise DownloadError(f"{archive.name} tries to write outside its folder, so it was not unpacked. "
                                    "Update Markus, then try again.")
            _check_space(folder.parent, sum(file.file_size for file in files.infolist()))
            files.extractall(new)
        (new / STAMP).write_text(sha256)
        for file in new.rglob("*"):
            if file.is_file():
                with open(file, "rb+") as data:
                    os.fsync(data.fileno())  # a power cut must not leave an engine with holes
        _check_engine(new)
        replaced = folder.exists()
        if replaced:
            _patiently(lambda: os.replace(folder, old))
        try:
            _patiently(lambda: os.replace(new, folder))
        except BaseException:
            if replaced:
                os.replace(old, folder)
            raise
    finally:
        shutil.rmtree(new, ignore_errors=True)
    if all((folder / file.relative_to(old)).exists() for file in old.rglob("*")):
        shutil.rmtree(old, ignore_errors=True)


def _check_space(folder: Path, needed: int):
    needed = int(needed * 1.1)  # Windows needs some room as well
    free = shutil.disk_usage(folder).free
    if free < needed:
        raise DownloadError(f"This needs {needed / 1e6:,.0f} MB of free space in {folder}, but only "
                            f"{free / 1e6:,.0f} MB are free. Free some space, then try again.")


def _correct(file: Path, size: int, sha256: str) -> bool:
    if size and _size(file) != size:
        return False
    if not sha256:
        return True
    with open(file, "rb") as data:
        return hashlib.file_digest(data, "sha256").hexdigest() == sha256


@cache
def _client() -> httpx.Client:
    """One client for every file, so many small ones share a connection."""
    context = httpx.create_ssl_context()
    context.load_default_certs()  # those in Windows, which virus scanners and offices add to
    # Short, because Stop has to wait for them, and a server can have several addresses of which one is dead.
    timeout = httpx.Timeout(5, connect=3)
    try:
        return httpx.Client(verify=context, follow_redirects=True, timeout=timeout)
    except (ImportError, ValueError, httpx.InvalidURL) as e:
        raise DownloadError("Markus cannot use the proxy that is set in Windows or in ALL_PROXY, HTTP_PROXY or "
                            "HTTPS_PROXY. Change it to one that starts with http://, then start Markus again.") from e


def _reason(host: str, code: int, error: Exception) -> str:
    if code in (404, 410):
        return f"{host} no longer has this file. Update Markus, then try again."
    if code:
        return f"{host} refused the download (error {code}). Try again later."
    if isinstance(error, httpx.ConnectError):
        return f"Markus cannot reach {host}. Check your internet connection, then try again."
    return f"The connection to {host} was lost. Check your internet connection, then try again to continue."


def _size(file: Path) -> int:
    try:
        return file.stat().st_size
    except FileNotFoundError:
        return 0


def _wait(seconds: float, cancelled):
    end = time.monotonic() + seconds
    while not cancelled():
        if time.monotonic() >= end:
            return
        time.sleep(0.05)
    raise DownloadError(STOPPED)


@contextmanager
def _alone(target: Path, wait):
    """Let one program at a time work on target.

    Windows frees the lock when its program ends, even after a crash."""
    lock = target.with_name(target.name + ".lock")
    with _explained(target.parent):
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with _patiently(lambda: open(lock, "w")) as file:
                while not _locked(file):
                    wait()
                yield
        finally:
            with suppress(OSError):  # another program is waiting for it
                lock.unlink()


def _locked(file) -> bool:
    try:
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        return True
    except OSError:
        return False


@contextmanager
def _explained(folder: Path):
    """Turn disk errors into a sentence for the user."""
    try:
        yield
    except OSError as e:
        if e.errno == errno.ENOSPC:
            raise DownloadError(f"The disk is full. Free some space for {folder}, then try again.") from e
        raise DownloadError(f"Markus cannot write to {folder} ({e.strerror}). Close other programs that use "
                            "this folder, check that you may change it, then try again.") from e
