"""Commission the one sealed judge binary, then hand the ingress socket to it."""
import hashlib
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import shutil
import tarfile
import tempfile

spec = json.loads(os.environ["AONOHAKO_TRIAL_INSTALL"])
root = Path(tempfile.mkdtemp(prefix="fleet-judge-"))
root.chmod(0o711)
parts = root / "parts"
parts.mkdir(mode=0o700)
paths = {i: parts / i for i in spec["chunks"]}
identity = None
bearer = None


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else hashlib.sha256(f.read()).hexdigest()


def combine(kind):
    dest = root / kind
    with dest.open("wb") as out:
        for part in spec["files"][kind]["parts"]:
            with paths[part].open("rb") as f:
                shutil.copyfileobj(f, out)
    if digest(dest) != spec["files"][kind]["sha256"]:
        raise ValueError("unexpected file digest")
    return dest


class Bootstrap(BaseHTTPRequestHandler):
    def reply(self, code, data):
        msg = json.dumps(data, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(msg)))
        self.end_headers()
        self.wfile.write(msg)

    def do_GET(self):
        self.reply(200 if self.path == "/commission/status" else 404, {"stage": "commission", "revision": os.environ["K_REVISION"], "service": os.environ["K_SERVICE"]})

    def do_POST(self):
        global identity, bearer
        size = int(self.headers.get("Content-Length", "-1"))
        key = self.path.removeprefix("/commission/chunk/")
        if self.path.startswith("/commission/chunk/") and key in paths:
            if not 0 < size <= 12 * (1 << 20):
                return self.reply(413, {})
            raw = self.rfile.read(size)
            if hashlib.sha256(raw).hexdigest() != spec["chunks"][key]:
                return self.reply(400, {})
            paths[key].write_bytes(raw)
            return self.reply(200, {"part": key})
        if self.path != "/commission/finish" or not 0 < size <= 256:
            return self.reply(404, {})
        try:
            token = json.loads(self.rfile.read(size))["bearer"]
            if type(token) is not str or len(token) != 64 or hashlib.sha256(token.encode()).hexdigest() != spec["bearer_sha256"]:
                return self.reply(403, {})
            if not all(p.exists() for p in paths.values()):
                return self.reply(409, {})
            server = combine("server")
            server.chmod(0o755)
            panel = combine("panel")
            probe_dir = root / "probes"
            probe_dir.mkdir(mode=0o700)
            panel.rename(probe_dir / "panel.tar.gz")
            runtime = combine("runtime")
            runtime_dir = Path("/tmp/clock-runtime")
            runtime_dir.mkdir(mode=0o755)
            with tarfile.open(runtime, "r:gz") as tar:
                for entry in tar:
                    name = Path(entry.name)
                    if name.is_absolute() or ".." in name.parts or not entry.isfile():
                        raise ValueError("unknown runtime archive member")
                    dest = runtime_dir / name
                    dest.parent.mkdir(exist_ok=True, parents=True)
                    with dest.open("xb") as f:
                        shutil.copyfileobj(tar.extractfile(entry), f)
                    dest.chmod(0o755 if entry.mode & 0o111 else 0o644)
            erlang = Path("/usr/lib/erlang")
            bundled_erlang = runtime_dir / "erlang"
            if not erlang.exists():
                shutil.copytree(bundled_erlang, erlang)
            compiler_path = "/usr/local/go/bin:/usr/local/cargo/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/usr/sbin:/bin:/sbin"
            if shutil.which("node", path=compiler_path) is None:
                installed_node = Path("/usr/local/bin/node")
                shutil.copy2(runtime_dir / "node/bin/node", installed_node)
                installed_node.chmod(0o755)
            for executable in ("erl", "erlc"):
                if shutil.which(executable, path=compiler_path) is None:
                    source = erlang / "bin" / executable
                    if not os.access(source, os.X_OK):
                        raise ValueError("enrolled Erlang launcher is unavailable")
                    (Path("/usr/local/bin") / executable).symlink_to(source)
            if not list(erlang.glob("erts-*/bin/erlexec")):
                raise ValueError("enrolled Erlang native launcher is unavailable")
            runtime.unlink()
            shutil.rmtree(parts)
            work = Path("/var/aono-clock-work")
            work.chmod(0o755)
            fs = os.statvfs(work)
            affinity = sorted(os.sched_getaffinity(0))
            cpu = min(affinity)
            os.sched_setaffinity(0, {cpu})
            if sorted(os.sched_getaffinity(0)) != [cpu]:
                raise ValueError("could not pin judge")
            bearer = token
            identity = dict(revision=os.environ["K_REVISION"], service=os.environ["K_SERVICE"],
                            available_affinity=affinity, pinned_cpu=cpu,
                            work_root_bytes=fs.f_frsize*fs.f_blocks, work_root_files=fs.f_files,
                            cpu_model=next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name")),
                            server_sha256=spec["files"]["server"]["sha256"], runtime_sha256=spec["files"]["runtime"]["sha256"],
                            panel_sha256=spec["files"]["panel"]["sha256"])
            self.reply(200, identity)
        except (ValueError, OSError, KeyError, tarfile.TarError) as e:
            print("commission failed:", type(e).__name__, str(e)[:150], flush=True)
            self.reply(500, {"error": type(e).__name__})

    def log_message(self, *_):
        pass


with HTTPServer(("0.0.0.0", int(os.environ["PORT"])), Bootstrap) as http:
    while identity is None:
        http.handle_request()
env = {k: os.environ[k] for k in ("PATH", "PORT", "K_REVISION", "K_SERVICE", "K_CONFIGURATION", "AONOHAKO_NATIVE_CPU_PROFILE") if k in os.environ}
env.update(AONOHAKO_DEPLOYMENT_TARGET="cloudrun", AONOHAKO_TRUSTED_RUNNER_INGRESS="true",
           AONOHAKO_REQUIRE_WORK_ROOT_TMPFS="true", AONOHAKO_WORK_ROOT_MAX_FILES=str(1<<20), AONOHAKO_INBOUND_AUTH="bearer", AONOHAKO_API_BEARER_TOKEN=bearer,
           AONOHAKO_EXECUTION_TRANSPORT="embedded", AONOHAKO_SANDBOX_BACKEND="helper",
           AONOHAKO_WORK_ROOT="/var/aono-clock-work", AONOHAKO_WORK_ROOT_MAX_BYTES=str(256<<20),
           AONOHAKO_MAX_ACTIVE_RUNS="1", AONOHAKO_CPU_NORMALIZATION="false", AONOHAKO_CPU_SHORT_CASE_SAMPLING="false",
           AONOHAKO_DURANTE_OBSERVE="off", AONOHAKO_CLOCK_PROBE_DIR=str(root/"probes"), AONOHAKO_CLOCK_PROBE_IMAGE=spec["image"])
os.umask(0o022)
os.execve(root/"server", [str(root/"server")], env)
