"""Enroll a registered runtime bundle before passing requests to the study guest."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import tarfile
import tempfile

from clock_bootstrap import Server

CHUNKS = json.loads(os.environ["RUNTIME_PART_SHA256"])
EXPECTED = os.environ["RUNTIME_ARCHIVE_SHA256"]
ROOT = Path("/tmp/clock-runtime")
PARTS = Path(tempfile.mkdtemp(prefix="clock-parts-"))


class RuntimeServer(Server):
    def handle_route(self, data):
        if self.path.startswith("/runtime/") and data is not None:
            index = self.path[len("/runtime/"):]
            if index not in {str(i) for i in range(len(CHUNKS))}:
                return self.reply(400, b"{}")
            if hashlib.sha256(data).hexdigest() != CHUNKS[int(index)]:
                return self.reply(400, b"{}")
            (PARTS / index).write_bytes(data)
            return self.reply(200, b"{}")
        if self.path == "/enroll" and not ROOT.exists():
            try:
                self.install_bundle()
            except (ValueError, OSError, tarfile.TarError) as err:
                print(f"runtime installation failed: {err}", flush=True)
                return self.reply(409, b'{"error":"incomplete runtime bundle"}')
        return super().handle_route(data)

    @staticmethod
    def install_bundle():
        archive = PARTS / "runtime.tar.gz"
        checksum = hashlib.sha256()
        with archive.open("wb") as output:
            for i in range(len(CHUNKS)):
                with (PARTS / str(i)).open("rb") as src:
                    while block := src.read(1024 * 1024):
                        output.write(block)
                        checksum.update(block)
        if checksum.hexdigest() != EXPECTED:
            raise ValueError("runtime bundle hash mismatch")
        installed = Path(tempfile.mkdtemp(prefix="clock-otp-node-"))
        try:
            with tarfile.open(archive, mode="r:gz") as src:
                for member in src:
                    path = PurePosixPath(member.name)
                    if path.is_absolute() or ".." in path.parts or not member.isfile():
                        raise ValueError("invalid runtime member")
                    output = installed / path
                    output.parent.mkdir(parents=True, exist_ok=True)
                    with output.open("xb") as dest:
                        shutil.copyfileobj(src.extractfile(member), dest)
                    output.chmod(0o755 if member.mode & 0o111 else 0o644)
            installed.rename(ROOT)
        finally:
            if installed.exists():
                shutil.rmtree(installed)
        shutil.rmtree(PARTS)
