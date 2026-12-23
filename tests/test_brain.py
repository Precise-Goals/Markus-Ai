import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

import settings
from Core.brain_engine import MarkusBrain


class FakeModel(BaseHTTPRequestHandler):
    """Stands in for llama-server: records requests and streams a fixed answer."""

    def do_GET(self):
        self.send_response(200)
        self.end_headers()

    def do_POST(self):
        self.server.asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200)
        self.end_headers()
        for piece in self.server.answer:
            line = json.dumps({"choices": [{"delta": {"content": piece}}]})
            self.wfile.write(f"data: {line}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *args):
        pass


class BrainTest(unittest.TestCase):
    def setUp(self):
        settings.SETTINGS_FILE.unlink(missing_ok=True)
        self.server = HTTPServer(("127.0.0.1", 0), FakeModel)
        self.server.asked, self.server.answer = [], ["Hi ", "there."]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.brain = MarkusBrain(port=self.server.server_port)
        self.addCleanup(self.brain.close)

    def system_message(self):
        return self.server.asked[-1]["messages"][0]["content"]

    def test_a_new_name_works_from_the_next_sentence(self):
        self.assertEqual("".join(self.brain.stream_cleaned_tokens("hello")), "Hi there.")
        self.assertIn("You are Markus,", self.system_message())
        settings.update(ai_name="Luna")
        list(self.brain.stream_cleaned_tokens("hello"))
        self.assertIn("You are Luna,", self.system_message())
