"""Start the fixed measurement server after receiving its SHA-256-bound archive once."""
import hashlib
import http.server
import io
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request

EXPECTED = os.environ["PANEL_ARCHIVE_SHA256"]
CHILD = "http://127.0.0.1:8091"
worker = None


def enroll(data):
    if hashlib.sha256(data).hexdigest() != EXPECTED:
        raise ValueError("wrong archive digest")
    root = Path(tempfile.mkdtemp(prefix="clock-"))
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        seen = set()
        for member in archive:
            name = PurePosixPath(member.name)
            if name.is_absolute() or ".." in name.parts or name in seen or not member.isfile():
                raise ValueError("invalid member")
            seen.add(name)
            out = root.joinpath(*name.parts)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(archive.extractfile(member).read())
            out.chmod(0o755 if member.mode & 0o111 else 0o600)
    proc = subprocess.Popen([sys.executable, "-B", root/"guest.py", "--root", root], cwd=root,
                            env=dict(os.environ, PORT="8091"))
    for _ in range(120):
        if proc.poll() is not None:
            raise RuntimeError("guest exited during enrollment")
        try:
            with urllib.request.urlopen(CHILD+"/identity", timeout=5) as response:
                return proc, response.read()
        except urllib.error.URLError:
            time.sleep(.25)
    raise RuntimeError("guest did not become ready")


class Server(http.server.BaseHTTPRequestHandler):
    def reply(self, status, data):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.handle_route(None)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "-1"))
        if not 0 <= length <= 30 * 1024 * 1024:
            return self.reply(413, b'{}')
        self.handle_route(self.rfile.read(length))

    def handle_route(self, data):
        global worker
        try:
            if self.path == "/enroll" and data is not None and worker is None:
                worker, info = enroll(data)
                return self.reply(200, info)
            if self.path not in ("/run", "/identity") or worker is None or worker.poll() is not None:
                return self.reply(409, b'{}')
            request = urllib.request.Request(CHILD+self.path, data=data, headers={"Content-Type":"application/json"})
            with urllib.request.urlopen(request,timeout=100) as response:
                self.reply(response.status,response.read())
        except Exception as err:
            print(type(err).__name__, str(err)[:250], file=sys.stderr, flush=True)
            self.reply(500,b'{"error":"measurement request failed"}')

    def log_message(self, *_):
        pass


if __name__ == "__main__":
    http.server.HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Server).serve_forever()
