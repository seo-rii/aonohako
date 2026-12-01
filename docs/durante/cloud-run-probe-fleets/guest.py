"""Execute the managed and native cases on the same pinned, waited-child clock."""
import argparse
from hashlib import sha256
from http.server import HTTPServer
import json
import os
from pathlib import Path
import signal
import subprocess

from native_guest import Handler, checked_path, file_sha, timed_out
from probe_guest import CalibratedPanel


class FleetPanel(CalibratedPanel):
    def __init__(self, root):
        root = root.resolve()
        super().__init__(root/"managed")
        self.root = root
        raw = (root/"panel.json").read_bytes()
        panel = json.loads(raw)
        if self.identity["panel_sha256"] != panel["managed_panel_sha256"]:
            raise ValueError("different managed submissions")
        for name, expected in panel["files"].items():
            if file_sha(checked_path(root, name)) != expected:
                raise ValueError(f"changed enrolled file {name}")
        python = Path("/usr/bin/python3").resolve()
        exe = root/"native/program"
        runtime_hash = {"cpp":file_sha(exe), "cpython":file_sha(python)}
        self.identity["runtime_sha256"].update(runtime_hash)
        self.identity["runtime_versions"].update(cpp="enrolled static x86-64 executable",
            cpython=subprocess.check_output([python,"--version"],text=True).strip())
        for row in panel["cases"]:
            lang = row["language"]
            if lang not in runtime_hash:
                continue
            path = root / ("native/program" if lang == "cpp" else "native/native.py")
            data = checked_path(root, row["input"]).read_bytes()
            if (row["case"] in self.cases or file_sha(path) != row["program_sha256"]
                    or sha256(data).hexdigest() != row["input_sha256"]
                    or sha256(row["expected_stdout"].encode()).hexdigest() != row["stdout_sha256"]):
                raise ValueError("invalid native case")
            argv = [str(exe)] if lang == "cpp" else [str(python),str(path)]
            self.cases[row["case"]] = (argv, data, row, runtime_hash[lang])
        if set(self.cases) != {row["case"] for row in panel["cases"]}:
            raise ValueError("unexpected panel composition")
        self.identity.update(guest_sha256=file_sha(Path(__file__)), probe_guest_sha256=file_sha(root/"probe_guest.py"),
                             panel_sha256=sha256(raw).hexdigest())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root",type=Path,required=True)
    panel = FleetPanel(cli.parse_args().root)
    signal.signal(signal.SIGALRM, timed_out)
    with HTTPServer(("0.0.0.0",int(os.environ.get("PORT","8080"))),Handler) as server:
        server.panel = panel
        server.serve_forever()
