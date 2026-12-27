"""Serve results/listen.html and save answers to results/answers.json.

python3 serve.py [address] [port]   Serves that one page and nothing else.
"""

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RESULTS = Path(__file__).resolve().parent / "results"
ANSWERS = RESULTS / "answers.json"
MAX_BYTES = 200_000


class Handler(BaseHTTPRequestHandler):
    def reply(self, status: int, kind: str = "text/plain", body: bytes = b"") -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path == "/":
            page = (RESULTS / "listen.html").read_bytes()
            self.reply(200, "text/html; charset=utf-8", page)
        elif self.path == "/answers":
            saved = ANSWERS.read_bytes() if ANSWERS.exists() else b"{}"
            self.reply(200, "application/json", saved)
        else:
            self.reply(404)

    def do_POST(self) -> None:
        size = int(self.headers.get("Content-Length") or 0)
        # Only JSON, so another website can't post here from someone's browser.
        is_json = self.headers.get("Content-Type") == "application/json"
        if self.path != "/answers" or not is_json or not 0 < size <= MAX_BYTES:
            return self.reply(400)
        try:
            answers = json.loads(self.rfile.read(size))
        except ValueError:
            return self.reply(400)
        if not isinstance(answers, dict):
            return self.reply(400)
        draft = ANSWERS.with_suffix(".tmp")
        draft.write_text(json.dumps(answers, indent=1))
        draft.replace(ANSWERS)
        self.reply(204)


if __name__ == "__main__":
    host = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 5199
    ThreadingHTTPServer((host, port), Handler).serve_forever()
