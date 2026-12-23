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

import httpx

from settings import _patiently

BUSY = {408, 416, 429}  # worth another try, like every 5xx
STOPPED = "Download stopped. Start it again to continue where it left off."


class DownloadError(Exception):
    """The download did not finish. The message is a sentence for the user."""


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


def unzip(archive: Path, folder: Path):
    """Make folder hold what is in the zip. It changes only once everything is unpacked.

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
        for file in new.rglob("*"):
            if file.is_file():
                with open(file, "rb+") as data:
                    os.fsync(data.fileno())  # a power cut must not leave an engine with holes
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
