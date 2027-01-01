import hashlib
import io
import tempfile
import threading
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch

import settings
from config import MODELS_DIR
from Core import downloads, llama_server
from Core.downloads import DownloadError, add_model, fetch, install, missing
from Core.llama_server import STANDARD_CHAT
from speech import speech_to_text
from tests import DATA

OLD_SPEECH = "models--mobiuslabsgmbh--faster-whisper-large-v3-turbo"
BODY = bytes(range(256)) * 1200
SHA256 = hashlib.sha256(BODY).hexdigest()


class Server(BaseHTTPRequestHandler):
    """Serves BODY. plan says how the next requests go wrong, in words or as extra headers;
    ranges is what was asked for."""

    plan, ranges, files = [], [], {}
    body = BODY

    def do_GET(self):
        full = self.files.get(self.path, self.body)
        start = int((self.headers["Range"] or "bytes=0-")[6:-1])
        self.ranges.append(start)
        how = self.plan.pop(0) if self.plan else "well"
        if "gzip" in self.headers["Accept-Encoding"]:  # as real servers do for text
            how = {"Content-Encoding": "gzip"}
        if isinstance(how, int):
            return self.send_error(how)
        if start and how != "no range":
            if start >= len(full):
                return self.send_error(416)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(full) - 1}/{len(full)}")
        else:
            start = 0
            self.send_response(200)
        body = full[start:]
        if how != "no length":
            self.send_header("Content-Length", str(len(body)))
        for header in how.items() if isinstance(how, dict) else ():
            self.send_header(*header)
        self.end_headers()
        self.wfile.write(body[:100_000] if how == "cut" else body)

    def log_message(self, *args):
        pass


class DownloadsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/file"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Server.plan, Server.ranges, Server.body = [], [], BODY
        self.folder = Path(tempfile.mkdtemp(dir=DATA))
        self.dest = self.folder / "new" / "model.gguf"
        self.part = self.folder / "new" / "model.gguf.part"
        wait = downloads._wait
        patcher = patch.object(downloads, "_wait", lambda seconds, cancelled: wait(min(seconds, 0.02), cancelled))
        patcher.start()
        self.addCleanup(patcher.stop)

    def leave_part(self, data):
        self.part.parent.mkdir(exist_ok=True)
        self.part.write_bytes(data)

    def assert_only_the_file(self):
        self.assertEqual(self.dest.read_bytes(), BODY)
        self.assertEqual([f.name for f in self.dest.parent.iterdir()], ["model.gguf"])


class FetchTest(DownloadsTest):
    def test_a_download_with_progress(self):
        seen = []
        fetch(self.url, self.dest, on_progress=lambda *args: seen.append(args))
        self.assert_only_the_file()
        self.assertEqual(seen[-1], (len(BODY), len(BODY)))
        self.assertLess(len(seen), 10)

    def test_a_cut_connection_continues(self):
        Server.plan = ["cut", 503, "cut", "cut"]
        fetch(self.url, self.dest, len(BODY))
        self.assert_only_the_file()
        self.assertEqual(Server.ranges, [0, 100_000, 100_000, 200_000, 300_000])

    def test_continues_after_a_restart(self):
        self.leave_part(BODY[:5000])
        fetch(self.url, self.dest, len(BODY))
        self.assert_only_the_file()
        self.assertEqual(Server.ranges, [5000])

    def test_starts_again_when_the_server_ignores_range(self):
        self.leave_part(BODY[:5000])
        Server.plan = ["no range"]
        fetch(self.url, self.dest, len(BODY))
        self.assert_only_the_file()

    def test_starts_again_when_the_part_is_too_long(self):
        for size in (len(BODY), 0):  # 0: the server has to say that it is too long
            with self.subTest(size=size):
                self.dest.unlink(missing_ok=True)
                self.leave_part(BODY + b"more")
                fetch(self.url, self.dest, size)
                self.assert_only_the_file()

    def test_a_complete_part_needs_no_internet(self):
        self.leave_part(BODY)
        fetch("http://127.0.0.1:9/file", self.dest, len(BODY))
        self.assert_only_the_file()

    def test_a_file_that_is_there_is_kept(self):
        fetch(self.url, self.dest)
        fetch(self.url, self.dest)
        self.assertEqual(Server.ranges, [0])

    def test_a_short_outage_is_survived(self):
        Server.plan = [408, 429, 503, 503, 503]
        fetch(self.url, self.dest)
        self.assert_only_the_file()

    def test_gives_up_after_six_tries_and_keeps_the_part(self):
        Server.plan = ["cut"] + [500] * 5
        with self.assertRaisesRegex(DownloadError, "127.0.0.1 refused the download .error 500"):
            fetch(self.url, self.dest)
        self.assertEqual((len(Server.ranges), self.part.stat().st_size), (6, 100_000))
        self.assertFalse(self.dest.exists())

    def test_a_missing_file_is_not_tried_again(self):
        Server.plan = [404]
        with self.assertRaisesRegex(DownloadError, "no longer has this file. Update Markus"):
            fetch(self.url, self.dest)
        self.assertEqual(Server.ranges, [0])

    def test_no_internet_or_no_answer(self):
        for error, reason in ((downloads.httpx.ConnectError(""), "cannot reach 127.0.0.1. Check your internet"),
                              (downloads.httpx.ReadTimeout(""), "connection to 127.0.0.1 was lost. Check your")):
            with self.subTest(reason), patch.object(downloads.httpx.Client, "stream", side_effect=error) as stream:
                with self.assertRaisesRegex(DownloadError, reason):
                    fetch(self.url, self.dest)
                self.assertEqual(stream.call_count, 6)

    def test_answers_that_cannot_be_the_file_are_refused(self):
        self.leave_part(BODY[:5000])
        for how in ("no length", {"Content-Type": "text/html; charset=utf-8"}, {"Content-Encoding": "gzip"}):
            for size in (0, len(BODY)):
                with self.subTest(how, size=size):
                    Server.plan = [how]
                    with self.assertRaisesRegex(DownloadError, "sign-in page"):
                        fetch(self.url, self.dest, size)
                    self.assertEqual(self.part.read_bytes(), BODY[:5000])

    def test_a_sign_in_page_does_not_replace_the_part(self):
        self.leave_part(BODY[:5000])
        Server.plan = ["no range"]
        Server.body = b"Please sign in"
        with self.assertRaisesRegex(DownloadError, "sign-in page"):
            fetch(self.url, self.dest, len(BODY))
        self.assertEqual(self.part.read_bytes(), BODY[:5000])

    def test_wrong_bytes_never_replace_a_file(self):
        self.leave_part(b"")
        self.dest.write_bytes(b"older model")
        Server.body = BODY[::-1]
        with self.assertRaisesRegex(DownloadError, "model.gguf arrived damaged, so it was deleted. Try again"):
            fetch(self.url, self.dest, len(BODY), SHA256)
        self.assertEqual(self.dest.read_bytes(), b"older model")
        self.assertFalse(self.part.exists())
        Server.body = BODY
        fetch(self.url, self.dest, len(BODY), SHA256)
        self.assert_only_the_file()

    def test_a_useless_part_is_replaced_in_one_go(self):
        for part, ranges in ((bytes(5000), [5000, 0]), (bytes(len(BODY)), [0])):  # zeros, as after a power cut
            with self.subTest(ranges):
                Server.ranges.clear()
                self.dest.unlink(missing_ok=True)
                self.leave_part(part)
                fetch(self.url, self.dest, len(BODY), SHA256)
                self.assert_only_the_file()
                self.assertEqual(Server.ranges, ranges)

    def test_a_useless_part_and_wrong_bytes(self):
        self.leave_part(bytes(5000))
        Server.body = BODY[::-1]
        with self.assertRaisesRegex(DownloadError, "arrived damaged"):
            fetch(self.url, self.dest, len(BODY), SHA256)
        self.assertEqual(Server.ranges, [5000, 0])

    def test_a_correct_file_is_not_downloaded_again(self):
        self.leave_part(b"")
        self.dest.write_bytes(BODY)
        fetch(self.url, self.dest, len(BODY), SHA256)
        self.assertEqual(Server.ranges, [])

    def test_a_proxy_that_cannot_be_used(self):
        self.addCleanup(downloads._client.cache_clear)
        for proxy in ("socks5://127.0.0.1:9", "ftp://127.0.0.1:9", "http://127.0.0.1:port"):
            downloads._client.cache_clear()
            with self.subTest(proxy), patch.dict(downloads.os.environ, {"ALL_PROXY": proxy}):
                with self.assertRaisesRegex(DownloadError, "cannot use the proxy .* starts with http://"):
                    fetch(self.url, self.dest)

    def test_stop_does_not_wait_long_for_a_stalled_connection(self):
        timeout = downloads._client().timeout
        self.assertLessEqual(max(timeout.connect, timeout.read), 5)

    def test_waiting_shows_what_the_other_program_has(self):
        self.leave_part(BODY[:5000])
        seen, stop = set(), iter([False] * 6)
        with self.assertRaisesRegex(DownloadError, "Download stopped"), downloads._alone(self.dest, None):
            fetch(self.url, self.dest, len(BODY), on_progress=lambda *args: seen.add(args),
                  cancelled=lambda: next(stop, True))
        self.assertEqual((seen, Server.ranges), ({(5000, len(BODY))}, []))

    def test_cancel_keeps_the_part(self):
        with self.assertRaisesRegex(DownloadError, "Download stopped"):
            fetch(self.url, self.dest, cancelled=lambda: self.part.exists())
        self.assertTrue(self.part.exists())
        self.assertFalse(self.dest.exists())

    def test_a_folder_that_cannot_be_changed(self):
        self.leave_part(b"")
        with patch.object(downloads.os, "replace", side_effect=PermissionError(13, "Access is denied")):
            with self.assertRaisesRegex(DownloadError, "cannot write to .*Access is denied.*try again"):
                fetch(self.url, self.dest)
        self.assertEqual(self.part.read_bytes(), BODY)  # the next try only has to move it

    def test_too_little_space_is_noticed_before_the_download(self):
        self.leave_part(BODY[:7200])
        with patch.object(downloads.shutil, "disk_usage", return_value=Mock(free=331_000)):
            with self.assertRaisesRegex(DownloadError, "needs 330 MB .* only 0 MB are free. Free some space"):
                fetch(self.url, self.dest, 300_007_200)
            self.assertEqual(Server.ranges, [])
            fetch(self.url, self.dest, len(BODY))  # only the rest has to fit
        self.assert_only_the_file()

    def test_a_disk_that_fills_up_meanwhile(self):
        self.leave_part(BODY[:5000])
        with patch.object(downloads.os, "fsync", side_effect=OSError(28, "No space left on device")):
            with self.assertRaisesRegex(DownloadError, "The disk is full. Free some space"):
                fetch(self.url, self.dest)
        self.assertTrue(self.part.exists())

    def test_two_programs_share_one_download(self):
        errors = []

        def run():
            try:
                fetch(self.url, self.dest, len(BODY), SHA256)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=run) for _ in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual((errors, Server.ranges), ([], [0]))
        self.assert_only_the_file()


class UnzipTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(dir=DATA))
        self.engine = self.folder / "llama-cpp"
        self.archive = self.folder / "llama-cpp.zip"
        self.pack({"llama-server.exe": "new", "ggml.dll": "new"})

    def pack(self, files):
        with zipfile.ZipFile(self.archive, "w") as archive:
            for name, text in files.items():
                archive.writestr(name, text)

    def old_engine(self, **more):
        for name, text in {"llama-server.exe": "old", "ggml.dll": "old", **more}.items():
            (self.engine / name).parent.mkdir(parents=True, exist_ok=True)
            (self.engine / name).write_text(text)

    def unzip(self):
        with downloads._alone(self.engine, None):
            downloads.unzip(self.archive, self.engine, "abc")

    def assert_engine(self, text, *others):
        self.assertEqual({f.name: f.read_text() for f in self.engine.iterdir() if f.name != downloads.STAMP},
                         {"llama-server.exe": text, "ggml.dll": text})
        self.assertEqual({f.name for f in self.folder.iterdir()}, {"llama-cpp", "llama-cpp.zip", *others})

    def test_a_new_engine(self):
        self.unzip()
        self.assert_engine("new")

    def test_an_old_engine_is_replaced(self):
        self.old_engine()
        self.unzip()
        self.assert_engine("new")

    def test_everything_is_on_the_disk_before_the_move(self):
        steps, replace = [], downloads.os.replace
        with patch.object(downloads.os, "fsync", side_effect=lambda file: steps.append("save")), \
                patch.object(downloads.os, "replace", side_effect=lambda *a: (steps.append("move"), replace(*a))):
            self.unzip()
        self.assertEqual(steps, ["save", "save", "save", "move"])

    def test_the_users_own_files_are_set_aside(self):
        self.old_engine(**{"models/mine.gguf": "mine"})
        self.unzip()
        old, = self.folder.glob("llama-cpp.old-*")
        self.assertEqual((old / "models/mine.gguf").read_text(), "mine")
        self.assert_engine("new", old.name)

    def test_entries_outside_the_folder_are_refused(self):
        for name in ("../evil.dll", "a/../../evil.dll", "C:/evil.dll", "/evil.dll", "..\\evil.dll"):
            with self.subTest(name):
                self.pack({"llama-server.exe": "new", name: "evil"})
                with self.assertRaisesRegex(DownloadError, "tries to write outside its folder"):
                    self.unzip()
                self.assertEqual([f.name for f in self.folder.iterdir()], ["llama-cpp.zip"])

    def test_a_failure_halfway_leaves_the_old_engine(self):
        self.old_engine()
        replace = downloads.os.replace

        def fail_on_new(source, target):
            if Path(source).name == "llama-cpp.new":
                raise OSError(5, "Input/output error")
            replace(source, target)

        for name, broken in (("os.replace", fail_on_new), ("zipfile.ZipFile.extractall", OSError(28, "full"))):
            with self.subTest(name), patch(name, side_effect=broken), self.assertRaises(DownloadError):
                self.unzip()
            self.assert_engine("old")

    def test_leftovers_of_a_crash_are_not_mixed_in(self):
        (self.folder / "llama-cpp.new").mkdir()
        (self.folder / "llama-cpp.new" / "ggml-old.dll").write_text("old")
        self.unzip()
        self.assert_engine("new")

    def test_an_engine_in_use(self):
        self.old_engine()
        with open(self.engine / "ggml.dll"), self.assertRaisesRegex(DownloadError, "Close other programs"):
            self.unzip()
        self.assert_engine("old")

    def test_too_little_space(self):
        with patch.object(downloads.shutil, "disk_usage", return_value=Mock(free=1)):
            with self.assertRaisesRegex(DownloadError, "Free some space"):
                self.unzip()
        self.assertFalse(self.engine.exists())


class ComponentsTest(DownloadsTest):
    """The real components, with small files from the test server."""

    def setUp(self):
        super().setUp()
        settings.SETTINGS_FILE.unlink(missing_ok=True)
        zipped = io.BytesIO()
        with zipfile.ZipFile(zipped, "w") as archive:
            archive.writestr("llama-server.exe", "engine")
        self.components, Server.files = {}, {}
        for c in downloads.COMPONENTS:
            data = zipped.getvalue() if c.unzip else b"GGUF" + c.name.encode()
            Server.files["/" + c.name] = data
            self.components[c.name] = c._replace(
                url=self.url.replace("file", c.name), size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                dest=self.folder / c.dest.relative_to(MODELS_DIR))
        for module, name, value in ((downloads, "COMPONENTS", tuple(self.components.values())),
                                    (llama_server, "MODELS_DIR", str(self.folder))):
            patcher = patch.object(module, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

        # Most tests are about the other components, so speech recognition is already there.
        for c in downloads.COMPONENTS:
            if c.name.startswith("speech-"):
                self.add(f"{OLD_SPEECH}/snapshots/0a36/{c.dest.name}")

    def add(self, name):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"GGUF")
        return path

    def names(self, *args, **options):
        return [c.name for c in missing(*args, **options)]

    def test_everything_missing_is_installed_where_the_engine_looks(self):
        self.assertEqual(self.names(), ["llama.cpp", "gemma-4-e2b"])
        for component in missing():
            install(component)
        self.assertEqual(self.names(), [])
        self.assertEqual(llama_server.engine_path().read_text(), "engine")
        self.assertEqual(llama_server.pick("chat"), STANDARD_CHAT[0])
        self.assertEqual({f.name for f in self.folder.iterdir()}, {"llama-cpp", "gemma-4-e2b", OLD_SPEECH})

    def test_a_model_that_is_already_there_is_not_needed(self):
        for name in STANDARD_CHAT:
            with self.subTest(name):
                model = self.add(f"elsewhere/{name.upper()}.gguf")
                self.assertEqual(self.names(), ["llama.cpp"])
                model.unlink()

    def test_a_model_the_user_chose_is_enough(self):
        self.add("mine.gguf")
        self.assertIn("gemma-4-e2b", self.names())
        settings.update(chat_model="mine")
        self.assertNotIn("gemma-4-e2b", self.names())
        settings.update(chat_model="deleted")
        self.assertIn("gemma-4-e2b", self.names())

    def test_waiting_for_the_engine_shows_what_the_other_program_has(self):
        engine, seen, stop = self.components["llama.cpp"], set(), iter([False] * 6)
        (self.folder / "llama-cpp.zip.part").write_bytes(b"PK")
        with self.assertRaisesRegex(DownloadError, "Download stopped"), downloads._alone(engine.dest, None):
            install(engine, lambda *args: seen.add(args), lambda: next(stop, True))
        self.assertEqual((seen, Server.ranges), ({(2, engine.size)}, []))

    def test_an_engine_from_an_older_version_is_replaced(self):
        self.add("llama-cpp/llama-server.exe").write_bytes(b"")
        for stamp in (None, "of another version"):
            if stamp:
                (self.folder / "llama-cpp" / downloads.STAMP).write_text(stamp)
            self.assertIn("llama.cpp", self.names())
            install(self.components["llama.cpp"])
            self.assertNotIn("llama.cpp", self.names())
            self.assertEqual(llama_server.engine_path().read_text(), "engine")
            self.assertEqual({f.name for f in self.folder.iterdir()}, {"llama-cpp", OLD_SPEECH})

    def test_an_engine_removed_by_an_antivirus_program(self):
        old, unpack, unzip = self.add("llama-cpp/llama-server.exe"), zipfile.ZipFile.extractall, downloads.unzip

        def remove_at_once(archive, folder):
            unpack(archive, folder)
            (folder / "llama-server.exe").unlink()

        def remove_later(archive, folder, sha256):
            unzip(archive, folder, sha256)
            (folder / "llama-server.exe").unlink()

        for target, name, action in ((zipfile.ZipFile, "extractall", remove_at_once),
                                     (downloads, "unzip", remove_later)):
            with self.subTest(name), patch.object(target, name, action):
                with self.assertRaisesRegex(DownloadError, r"antivirus program .* belongs in .*llama-cpp\.$"):
                    install(self.components["llama.cpp"])
                self.assertEqual(old.exists(), name == "extractall")  # the old engine stays while it can
                self.assertIn("llama.cpp", self.names())
        install(self.components["llama.cpp"])
        self.assertEqual(Server.ranges, [0])  # the zip was kept

    def test_speech_recognition_is_loaded_from_where_it_was_found(self):
        def loaded():
            with patch.object(speech_to_text, "WhisperModel") as model:
                speech_to_text.ConversationalSTT()
            return Path(model.call_args.args[0])

        old = self.folder / OLD_SPEECH / "snapshots" / "0a36"
        self.assertEqual(loaded(), old)
        (old / "model.bin").unlink()
        files = [c for c in missing() if c.title == "Speech recognition"]
        self.assertEqual([c.dest.name for c in files], ["config.json", "preprocessor_config.json", "tokenizer.json",
                                                        "vocabulary.json", "model.bin"])
        for file in files[:-1]:
            install(file)
        self.assertEqual(self.names()[-1:], ["speech-model.bin"])
        self.assertEqual(loaded(), Path(speech_to_text.MODEL_SIZE))
        install(files[-1])
        self.assertEqual(loaded(), self.folder / "faster-whisper-large-v3-turbo")
        self.assertNotIn("speech-model.bin", self.names())

    def test_two_programs_install_the_engine_once(self):
        engine, errors = self.components["llama.cpp"], []

        def run():
            try:
                install(engine)
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=run) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual((errors, Server.ranges), ([], [0]))
        self.assertEqual({f.name for f in self.folder.iterdir()}, {"llama-cpp", OLD_SPEECH})

    def test_an_engine_that_was_downloaded_but_not_unpacked_needs_no_internet(self):
        engine = self.components["llama.cpp"]
        with patch.object(downloads, "unzip", side_effect=OSError(5, "Input/output error")):
            with self.assertRaises(DownloadError):
                install(engine)
        install(engine)
        self.assertEqual((Server.ranges, self.names()), ([0], ["gemma-4-e2b"]))

    def test_eyes_are_only_listed_on_request(self):
        self.assertEqual(self.names(vision=True), ["llama.cpp", "gemma-4-e2b", "gemma-4-e2b-eyes"])
        for component in missing():
            install(component)
        self.assertEqual((self.names(), self.names(vision=True)), ([], ["gemma-4-e2b-eyes"]))
        install(missing(vision=True)[0])
        self.assertEqual(self.names(vision=True), [])
        self.assertEqual((llama_server.pick("chat"), llama_server.pick("vision")), (STANDARD_CHAT[0],) * 2)

    def test_the_older_chat_model_cannot_see(self):
        self.add(f"{STANDARD_CHAT[1]}.gguf")
        self.assertEqual(self.names(), ["llama.cpp"])
        self.assertEqual(self.names(vision=True), ["llama.cpp", "gemma-4-e2b", "gemma-4-e2b-eyes"])

    def test_eyes_go_beside_a_model_that_is_already_there(self):
        model = self.add("elsewhere/gemma-4-E2B-it-Q4_0.gguf")
        eyes = missing(vision=True)[-1]
        self.assertEqual((eyes.name, eyes.dest.parent), ("gemma-4-e2b-eyes", model.parent))
        install(eyes)
        self.assertIsNotNone(llama_server.find_models()[STANDARD_CHAT[0]].mmproj)
        self.assertEqual(self.names(vision=True), ["llama.cpp"])

    def test_another_model_that_can_see_is_enough(self):
        self.add("own/look-q4.gguf")
        self.assertIn("gemma-4-e2b-eyes", self.names(vision=True))
        self.add("own/mmproj-look-f16.gguf")
        settings.update(chat_model="look-q4")
        self.assertEqual(self.names(vision=True), ["llama.cpp"])

    def test_a_new_model_replaces_a_choice_that_is_gone(self):
        self.add("blind.gguf")
        for lost in ("deleted", "blind"):
            settings.update(chat_model="deleted", vision_model=lost)
            for component in self.components.values():
                install(component)
            self.assertEqual(settings.load()["chat_model"], "")
            self.assertEqual(llama_server.pick("vision"), STANDARD_CHAT[0])

    def test_a_new_model_does_not_replace_a_choice_that_works(self):
        self.add("own/mine.gguf")
        self.add("own/mmproj-mine.gguf")
        settings.update(chat_model="mine", vision_model="mine")
        for component in self.components.values():
            install(component)
        self.assertEqual((llama_server.pick("chat"), llama_server.pick("vision")), ("mine", "mine"))

    def test_settings_that_cannot_be_saved(self):
        settings.update(chat_model="deleted")
        with patch.object(settings, "update", side_effect=PermissionError(13, "Access is denied")):
            with self.assertRaisesRegex(DownloadError, "cannot write to .*Access is denied"):
                install(self.components["gemma-4-e2b"])

    def test_a_model_elsewhere_is_added_once(self):
        file = Path(tempfile.mkdtemp(dir=DATA), "My Model-Q4.gguf").resolve()
        file.write_bytes(b"GGUF...")
        for path in (str(file), f' "{file}" '):
            self.assertEqual(add_model(path), "my model-q4")
        self.assertEqual(settings.load()["model_files"], [str(file)])
        self.assertEqual(llama_server.find_models()["my model-q4"].path, file)

    def test_a_model_in_the_models_folder_needs_no_entry(self):
        self.assertEqual(add_model(str(self.add("a/tiny.gguf"))), "tiny")
        self.assertEqual(settings.load()["model_files"], [])

    def test_files_that_cannot_be_added(self):
        self.add("tiny.gguf")
        other = Path(tempfile.mkdtemp(dir=DATA))
        for name, content, reason in (
            ("gone.gguf", None, "cannot open .*gone.gguf.*Check the path"),
            (".", None, "cannot open .*Check the path"),
            ("notes.gguf", b"hello", "notes.gguf is not a GGUF model. Choose"),
            ("empty.gguf", b"", "not a GGUF model"),
            ("tiny-mmproj-f16.gguf", b"GGUF", "lets a model see. Keep it in the same folder"),
            ("tiny.gguf", b"GGUF", "already another model called tiny. Rename"),
        ):
            with self.subTest(name):
                if content is not None:
                    (other / name).write_bytes(content)
                with self.assertRaisesRegex(DownloadError, reason):
                    add_model(str(other / name))
        self.assertEqual(settings.load()["model_files"], [])
        settings.update(model_files=["gone.gguf"] * 30)
        (other / "one-more.gguf").write_bytes(b"GGUF")
        with self.assertRaisesRegex(DownloadError, "at most 30 entries"):
            add_model(str(other / "one-more.gguf"))
