"""Run the fixed boot probes and longer targets with the same wait4 clock."""
import argparse
from hashlib import sha256
from http.server import HTTPServer
import json
import os
from pathlib import Path
import signal

from managed_guest import ManagedPanel, runtime_commands
from native_guest import Handler, checked_path, file_sha, timed_out


class LongPanel(ManagedPanel):
    def __init__(self, root):
        root = root.resolve()
        available = sorted(os.sched_getaffinity(0))
        os.sched_setaffinity(0, {available[0]})
        super().__init__(root / "controls")
        self.root = root
        manifest = json.loads((root / "panel.json").read_bytes())
        if self.identity["panel_sha256"] != manifest["control_panel_sha256"] or set(self.cases) != set(manifest["controls"]):
            raise ValueError("boot probes differ from the fixed panel")
        target_root = root / "targets"
        commands = runtime_commands(target_root)
        beam_args = commands["beam"][0]
        beam_args[beam_args.index("vm_suite")] = "managed_panel"
        self.targets = []
        self.reference_order = manifest["orders"]["gce"]
        data = {}
        for target in manifest["targets"]:
            key, lang = target["case"], target["runtime"]
            argv, _, executable, _ = commands[lang]
            path = checked_path(target_root, target["input"])
            if path not in data:
                data[path] = path.read_bytes()
            input_bytes = data[path]
            runtime_sha = self.identity["runtime_sha256"][lang]
            if (key in self.cases or file_sha(executable) != runtime_sha
                    or sha256(input_bytes).hexdigest() != target["input_sha256"]
                    or file_sha(checked_path(target_root, target["program"])) != target["program_sha256"]
                    or file_sha(checked_path(target_root, target["expected"])) != target["stdout_sha256"]):
                raise ValueError(f"different runtime, program, input or answer for {key}")
            self.cases[key] = argv, input_bytes, target, runtime_sha
            self.targets.append(key)
        self.identity.update(available_affinity=available, guest_sha256=file_sha(Path(__file__)),
                             managed_guest_sha256=file_sha(root / "managed_guest.py"),
                             panel_sha256=file_sha(root / "panel.json"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--batch", choices=["gce"])
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    panel = LongPanel(args.root)
    signal.signal(signal.SIGALRM, timed_out)
    if args.batch:
        if args.out is None or panel.identity["available_affinity"] != [1]:
            raise ValueError("reference process must start pinned to logical CPU 1")
        args.out.mkdir(exist_ok=True, parents=True)
        with (args.out / "identity.json").open("x") as stream:
            json.dump(panel.identity, stream, sort_keys=True)
        with (args.out / "trials.jsonl").open("x") as stream:
            for case, rep in panel.reference_order:
                print(json.dumps(panel.run(case, rep), sort_keys=True), file=stream, flush=True)
    else:
        with HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler) as server:
            server.panel = panel
            server.serve_forever()
