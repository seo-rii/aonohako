"""Native CPU benchmark HTTP service for an immutable, trusted workload panel."""
import argparse
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import subprocess
import tempfile
import time
from uuid import uuid4


def file_sha(path):
    with path.open("rb") as f:
        result = sha256()
        for block in iter(lambda: f.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def checked_path(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or Path(relative).is_absolute():
        raise ValueError("panel file outside the sealed directory")
    return path


def resolve_interpreter(command):
    # Interpreter path spelling does not establish identity. Record the hash
    # of the actual resolved ELF separately from the registered source hash.
    found = shutil.which(command)
    if found is None:
        raise ValueError("missing registered interpreter " + command)
    return Path(found).resolve()


class Panel:
    def __init__(self, root):
        self.root = root.resolve()
        data = (self.root / "panel.json").read_bytes()
        manifest = json.loads(data)
        files = manifest["files"]
        for name, expected in files.items():
            if file_sha(checked_path(self.root, name)) != expected:
                raise ValueError("changed panel file " + name)
        self.cases = {}
        runtimes = {}
        for row in manifest["cases"]:
            key = row["case"]
            args = row["command"]
            if key in self.cases or not isinstance(args, list) or len(args) not in (1, 2):
                raise ValueError("duplicate case or unexpected command")
            # A static target is the only argument. For interpreted targets
            # the sealed script is the second argument and the first is its runtime.
            submitted = checked_path(self.root, args[-1])
            if files[str(submitted.relative_to(self.root))] != row["program_sha256"]:
                raise ValueError("registered program differs for " + key)
            if len(args) == 1:
                argv = [str(submitted)]
                elf_sha = row["program_sha256"]
            else:
                exe = resolve_interpreter(args[0])
                name = str(exe)
                if name not in runtimes:
                    runtimes[name] = file_sha(exe)
                elf_sha = runtimes[name]
                argv = [name, str(submitted)]
            stdin = row["stdin"].encode()
            if sha256(stdin).hexdigest() != row["input_sha256"]:
                raise ValueError("registered input differs for " + key)
            if sha256(row["expected_stdout"].encode()).hexdigest() != row["stdout_sha256"]:
                raise ValueError("registered answer differs for " + key)
            self.cases[key] = (argv, stdin, row, elf_sha)
        self.ordinal = 0
        cpuinfo = Path("/proc/cpuinfo").read_text()
        self.identity = dict(instance_uuid=str(uuid4()), service=os.environ.get("K_SERVICE", ""),
                             revision=os.environ.get("K_REVISION", ""), panel_sha256=sha256(data).hexdigest(),
                             guest_sha256=file_sha(Path(__file__).resolve()), kernel=platform.release(),
                             cpu_model=next((line.split(":", 1)[1].strip() for line in cpuinfo.splitlines()
                                             if line.startswith("model name") and ":" in line), "unknown"),
                             runtime_sha256=runtimes, accounting="linux_wait4_child_user_plus_system_us")

    def run(self, key, rep):
        argv, data, row, executable_sha = self.cases[key]
        self.ordinal += 1
        # Start a fresh child, including interpreter/JIT initialization. Linux
        # wait4 includes reaped descendant CPU in the waited-on child's usage.
        # The panel's multiprocess workload joins its children before returning.
        with tempfile.TemporaryFile() as inp, tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            inp.write(data)
            inp.seek(0)
            start = time.monotonic_ns()
            child = subprocess.Popen(argv, cwd=self.root, stdin=inp, stdout=out, stderr=err, start_new_session=True)
            try:
                signal.alarm(60)
                _, status, usage = os.wait4(child.pid, 0)
            except BaseException:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
                raise
            finally:
                signal.alarm(0)
            elapsed = time.monotonic_ns() - start
            child.returncode = os.waitstatus_to_exitcode(status)
            out.seek(0)
            observed = sha256(out.read()).hexdigest()
            if child.returncode or err.tell() or observed != row["stdout_sha256"]:
                raise RuntimeError(f"target failed for {key} (return code {child.returncode}, output SHA-256 {observed})")
        user_ns = round(usage.ru_utime * 1_000_000) * 1000
        system_ns = round(usage.ru_stime * 1_000_000) * 1000
        return dict(case=key, rep=rep, ordinal=self.ordinal, program_sha256=row["program_sha256"],
                    executable_sha256=executable_sha, input_sha256=row["input_sha256"], stdout_sha256=observed,
                    user_ns=user_ns, system_ns=system_ns, cpu_ns=user_ns + system_ns, elapsed_ns=elapsed,
                    returncode=child.returncode, **self.identity)


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data):
        body = json.dumps(data, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/identity":
            self.reply(200, self.server.panel.identity)
        else:
            self.reply(404, {"error": "unknown endpoint"})

    def do_POST(self):
        if self.path != "/run":
            self.reply(404, {"error": "unknown endpoint"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 2048:
                raise ValueError("invalid length")
            request = json.loads(self.rfile.read(length))
            if not isinstance(request, dict) or set(request) != {"case", "rep"}:
                raise ValueError("expected case and rep")
            key, rep = request["case"], request["rep"]
            if not isinstance(key, str) or key not in self.server.panel.cases or type(rep) is not int or rep < 0:
                raise ValueError("invalid registered case or repetition")
        except (ValueError, UnicodeError):
            self.reply(400, {"error": "invalid registered run request"})
            return
        try:
            result = self.server.panel.run(key, rep)
        except (RuntimeError, OSError) as exc:
            self.reply(500, {"error": str(exc)})
            return
        self.reply(200, result)


def timed_out(signum, frame):
    raise TimeoutError("native benchmark exceeded its wall watchdog")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    panel = Panel(args.root)
    signal.signal(signal.SIGALRM, timed_out)
    with HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler) as server:
        server.panel = panel
        server.serve_forever()
