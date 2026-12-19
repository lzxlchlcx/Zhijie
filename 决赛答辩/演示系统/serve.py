"""Optional loopback-only mode. Double-clicking index.html needs no server."""
import argparse
import json
import secrets
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
MIME = {"index.html": "text/html", "ui.css": "text/css", "app.js": "text/javascript",
        "records.js": "text/javascript"}
LOCK = threading.Lock()
TOKEN = secrets.token_hex(24)


class Viewer(BaseHTTPRequestHandler):
    def answer(self, body, mime="application/json", status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; "
                         "style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def valid_host(self):
        return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}",
                                             f"localhost:{self.server.server_port}")

    def do_GET(self):
        if not self.valid_host():
            return self.answer(b"{}", status=403)
        name = "index.html" if self.path == "/" else self.path[1:]
        if name not in MIME:
            return self.answer(b"{}", status=404)
        body = (HERE / name).read_bytes()
        if name == "index.html":
            body = body.replace(b'content="offline"', ('content="' + TOKEN + '"').encode())
        self.answer(body, MIME[name])

    def do_POST(self):
        if (self.path != "/trial" or not self.valid_host() or self.headers.get("X-Local-Trial") != TOKEN
                or self.headers.get("Origin") != "http://" + self.headers["Host"]
                or self.headers.get("Content-Length", "0") != "0" or "Transfer-Encoding" in self.headers):
            return self.answer(b"{}", status=403)
        if not LOCK.acquire(blocking=False):
            return self.answer(b"{}", status=409)
        try:
            # Keep identity configuration, SQLite and scratch files private to the worker.
            code = ("import json,trial; print(json.dumps(trial.snapshot(),ensure_ascii=False))")
            process = subprocess.run([sys.executable, "-B", "-c", code], cwd=HERE,
                                     capture_output=True, timeout=40)
            if process.returncode:
                print(process.stderr.decode(errors="replace")[-1500:], flush=True)
                return self.answer(b"{}", status=500)
            self.answer(json.dumps(json.loads(process.stdout)).encode())
        except subprocess.TimeoutExpired:
            self.answer(b"{}", status=504)
        finally:
            LOCK.release()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Viewer) as server:
        print(f"知界演示   http://127.0.0.1:{server.server_port}/   Ctrl+C 退出", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
