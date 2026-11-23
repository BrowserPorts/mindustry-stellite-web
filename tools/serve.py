#!/usr/bin/env python3
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class BrowserServer(ThreadingHTTPServer):
    request_queue_size = 64


class BrowserHandler(SimpleHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def end_headers(self):
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        super().end_headers()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", default=8000, type=int)
    options = parser.parse_args()
    root = Path(__file__).resolve().parents[1] / "dist"
    handler = partial(BrowserHandler, directory=root)
    with BrowserServer(("127.0.0.1", options.port), handler) as server:
        print(f"Mindustry at http://127.0.0.1:{server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
