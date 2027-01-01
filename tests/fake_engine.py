"""Acts like llama-server for tests: same arguments, same key check, canned answers."""

import json
import os
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

if "crash" in sys.argv:
    print("loading model\nerror: out of video memory")
    sys.exit(1)

if "child" in sys.argv:  # the real engine runs each model in a process of its own
    subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])

KEY = f"Bearer {os.environ['LLAMA_API_KEY']}"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.headers.get("Authorization") == KEY else 401)
        self.end_headers()

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        said = body["messages"][-1]["content"]
        if isinstance(said, list):  # a picture and a question
            said = said[-1]["text"]
        said = said.split("\n")[0]  # without the language note
        if said == "die":
            os._exit(1)
        if said == "wait":
            time.sleep(10)
        self.send_response(500 if said == "fail" else 200)
        self.end_headers()
        if said == "fail":
            self.wfile.write(b'{"error": {"message": "out of video memory"}}')
            return
        if said == "break":
            self.wfile.write(b'data: {"error": {"message": "out of video memory"}}\n\n')
            return
        pieces = {"nothing": [], "only a mood": ["[happy] "]}.get(said, ["[hap", "py] ", "Hi ", "there."])
        for piece in pieces if "grammar" in body else ["no rules"]:
            line = json.dumps({"choices": [{"delta": {"content": piece}}]})
            self.wfile.write(f"data: {line}\n\n".encode())
            if said == "die halfway" and piece == "Hi ":
                self.wfile.flush()
                os._exit(1)
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), Handler).serve_forever()
