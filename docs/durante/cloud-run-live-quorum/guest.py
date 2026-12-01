"""Measure fixed reference probes and issue sealed native worker requests on the same CPU."""
import argparse
from copy import copy
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.util
import json
import os
from pathlib import Path
import signal
import sys


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sealed_modules(root):
    # The two probe modules use bare imports. Bind only the exact files in this
    # package during import, leaving any surrounding interpreter modules intact.
    aliases = ("native_guest", "managed_guest")
    previous = {name: sys.modules.get(name) for name in aliases}
    try:
        for name in aliases:
            sys.modules[name] = load_module(name, root / "probes" / (name + ".py"))
        probes = load_module("sealed_probes", root / "probes/guest.py")
    finally:
        for name, module in previous.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module
    return probes, load_module("sealed_live", root / "live/guest.py")


class Panel:
    def __init__(self, root, worker_port):
        root = root.resolve()
        panel_bytes = (root / "panel.json").read_bytes()
        registry = json.loads(panel_bytes)
        probes, self.live_guest = sealed_modules(root)
        self.probes = probes.CalibratedPanel(root / "probes")
        self.controls = set(registry["controls"])
        self.targets = {row["case"] for row in registry["cases"]}
        if (len(self.controls) != 24 or len(self.targets) != 7
                or not self.controls.issubset(self.probes.cases)
                or self.probes.identity["panel_sha256"] != registry["probe_panel_sha256"]):
            raise ValueError("different probe enrollment")

        # The verified worker re-execs itself after dropping credentials.
        root.chmod(0o711)
        self.live = self.live_guest.LiveJudge(root / "live", worker_port)
        try:
            live_identity = self.live.identity
            probe_identity = self.probes.identity
            affinity = sorted(os.sched_getaffinity(self.live.worker.pid))
            if (affinity != probe_identity["affinity"] or len(affinity) != 1
                    or live_identity["cpu_model"] != probe_identity["cpu_model"]
                    or live_identity["panel_sha256"] != registry["live_panel_sha256"]
                    or live_identity["worker_sha256"] != registry["worker_sha256"]):
                raise ValueError("worker and probe enrollment or CPU differs")
            for row in registry["cases"]:
                original = self.live.cases[row["case"]]
                if original["limit_ms"] != 2000 or row != {k: v for k, v in original.items() if k != "stdin"}:
                    raise ValueError("different registered worker request")
                sealed = self.live_guest.body_for(original, self.live.files[original["artifact"]])
                if self.live_guest.digest(sealed) != original["body_sha256"]:
                    raise ValueError("different sealed worker request body")
            self.identity = {
                **live_identity, **probe_identity,
                "probe_identity": dict(probe_identity),
                "probe_panel_sha256": probe_identity["panel_sha256"],
                "probe_guest_sha256": probe_identity["guest_sha256"],
                "probe_payload_sha256": registry["probe_payload_sha256"],
                "live_panel_sha256": live_identity["panel_sha256"],
                "live_guest_sha256": live_identity["guest_sha256"],
                "live_payload_sha256": registry["live_payload_sha256"],
                "guest_sha256": sha256((root / "guest.py").read_bytes()).hexdigest(),
                "panel_sha256": sha256(panel_bytes).hexdigest(),
            }
            self.timed_out = probes.timed_out
        except BaseException:
            self.close()
            raise

    def close(self):
        self.live.close()

    def validate(self, request):
        if type(request) is not dict or set(request) not in ({"case", "rep"}, {"case", "rep", "raw_limit_ms"}):
            raise ValueError("unexpected request fields")
        name, rep = request["case"], request["rep"]
        if type(name) is not str or type(rep) is not int or rep < 0:
            raise ValueError("invalid case or repetition")
        if "raw_limit_ms" in request:
            limit = request["raw_limit_ms"]
            if type(limit) is not int or not 1 <= limit <= 600000 or name not in self.targets:
                raise ValueError("invalid registered execution or limit")
        elif name not in self.controls:
            raise ValueError("unknown calibration probe")

    def run(self, request):
        name, rep = request["case"], request["rep"]
        if "raw_limit_ms" not in request:
            return self.probes.run(name, rep) | self.identity
        original = self.live.cases[name]
        raw_limit_ms = request["raw_limit_ms"]
        row = original | {"limit_ms": raw_limit_ms}
        body = self.live_guest.body_for(row, self.live.files[row["artifact"]])
        row["body_sha256"] = self.live_guest.digest(body)
        # Reuse the exact enrolled transport, result parser and watchdog. Give
        # this one request a private registry view while sharing the live worker.
        view = copy(self.live)
        view.cases = {name: row}
        observed = view.run(name, rep)
        self.live.ordinal = view.ordinal
        return observed | self.identity | {
            "registered_body_sha256": original["body_sha256"], "raw_limit_ms": raw_limit_ms,
        }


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
            return self.reply(404, {"error": "unknown endpoint"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 2048:
                raise ValueError("invalid request length")
            request = json.loads(self.rfile.read(size))
            self.server.panel.validate(request)
        except (ValueError, UnicodeError):
            return self.reply(400, {"error": "invalid registered run request"})
        try:
            result = self.server.panel.run(request)
        except (ValueError, RuntimeError, OSError) as error:
            return self.reply(500, {"error": str(error)})
        return self.reply(200, result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    panel = Panel(cli.parse_args().root, 8092)
    try:
        signal.signal(signal.SIGALRM, panel.timed_out)
        with HTTPServer(("127.0.0.1", int(os.environ.get("PORT", "8091"))), Handler) as server:
            server.panel = panel
            server.serve_forever()
    finally:
        panel.close()
