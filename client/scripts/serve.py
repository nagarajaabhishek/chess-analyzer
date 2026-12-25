#!/usr/bin/env python3
"""Serve client/static on http://localhost:5173 (another port: serve.py 5180).

Like `python3 -m http.server`, but the browser asks for changed files every time.
Without that it can show a new page with old, saved styles and scripts.
"""
import functools
import http.server
import pathlib
import sys


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5173
    static = pathlib.Path(__file__).resolve().parent.parent / "static"
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", port), functools.partial(Handler, directory=str(static)))
    print(f"ChessNow: http://localhost:{port}  (Control-C stops it)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
