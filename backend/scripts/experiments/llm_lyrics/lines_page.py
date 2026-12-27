#!/usr/bin/env python3
"""Serve the page that compares line breaks, unlabelled. Reads results/lines/page.json; saves picks to results/lines/picks.json.

    python lines_page.py [port]

Only the shuffled lines go to the browser. Which column is which stays in results/lines/key.json.
"""

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
LINES = HERE / "results" / "lines"
PICKS = LINES / "picks.json"


class Handler(BaseHTTPRequestHandler):
    def reply(self, status: int, kind: str = "text/plain", body: bytes = b"", **headers) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_) -> None:
        pass

    def do_GET(self) -> None:
        if self.path == "/":
            self.reply(200, "text/html; charset=utf-8", (HERE / "lines_page.html").read_bytes())
        elif self.path == "/songs":
            self.reply(200, "application/json", (LINES / "page.json").read_bytes())
        elif self.path == "/answers":
            self.reply(200, "application/json", PICKS.read_bytes() if PICKS.exists() else b"{}")
        elif re.fullmatch(r"/audio/[0-9a-f-]{36}", self.path):
            self.audio(LINES / "audio" / f"{self.path[7:]}.mp3")
        else:
            self.reply(404)

    def audio(self, path: Path) -> None:
        """With ranges, so the browser can jump to a line."""
        if not path.exists():
            return self.reply(404)
        data = path.read_bytes()
        asked = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        if not asked:
            return self.reply(200, "audio/mpeg", data, Accept_Ranges="bytes")
        first, last = int(asked[1]), min(int(asked[2] or len(data)), len(data) - 1)
        if first > last:
            return self.reply(416, Content_Range=f"bytes */{len(data)}")
        self.reply(206, "audio/mpeg", data[first : last + 1], Accept_Ranges="bytes", Content_Range=f"bytes {first}-{last}/{len(data)}")

    def do_POST(self) -> None:
        size = int(self.headers.get("Content-Length") or 0)
        # Only JSON, so another website can't post here from someone's browser.
        if self.path != "/answers" or self.headers.get("Content-Type") != "application/json" or not 0 < size < 200_000:
            return self.reply(400)
        answers = json.loads(self.rfile.read(size))
        PICKS.write_text(json.dumps(answers, indent=1))
        self.reply(204)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 5198), Handler).serve_forever()
