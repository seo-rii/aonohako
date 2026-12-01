"""Use the sealed native guest and the same single-CPU policy for probes and submissions."""
import argparse
from hashlib import sha256
from http.server import HTTPServer
import json
import os
from pathlib import Path
import signal

from managed_guest import ManagedPanel
from native_guest import Handler, Panel, file_sha, timed_out


class CalibratedPanel(Panel):
    def __init__(self, root):
        self.root = root.resolve()
        self.ordinal = 0
        self.cases = {}
        original = os.sched_getaffinity(0)
        os.sched_setaffinity(0, {min(original)})
        raw = (self.root / "panel.json").read_bytes()
        panel = json.loads(raw)
        for name, digest in panel["subpanels"].items():
            if name not in ("controls", "holdout") or file_sha(self.root / name / "panel.json") != digest:
                raise ValueError("changed enrolled subpanel")
            group = ManagedPanel(self.root / name)
            if self.cases.keys() & group.cases.keys():
                raise ValueError("duplicate workload")
            if self.cases and group.identity["runtime_sha256"] != self.identity["runtime_sha256"]:
                raise ValueError("runtime differs between probe and holdout")
            self.cases.update(group.cases)
            self.identity = group.identity
        if set(self.cases) != {r["case"] for r in panel["cases"]}:
            raise ValueError("case registry differs")
        self.identity.update(panel_sha256=sha256(raw).hexdigest(), guest_sha256=file_sha(Path(__file__)),
                             managed_guest_sha256=file_sha(self.root / "managed_guest.py"),
                             available_affinity=sorted(original))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    panel = CalibratedPanel(cli.parse_args().root)
    signal.signal(signal.SIGALRM, timed_out)
    with HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler) as server:
        server.panel = panel
        server.serve_forever()
