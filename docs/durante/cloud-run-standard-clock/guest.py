"""Run a single standardized environment and its ordinary reference on each sealed program."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
from http.server import HTTPServer
import json
import os
from pathlib import Path
import signal
import subprocess

from managed_guest import runtime_commands
from native_guest import Handler, checked_path, file_sha, timed_out
from page_guest import PagePanel, set_policy


@contextmanager
def nursery_policy(policy):
    # All children inherit the same environment. PyPy interprets this setting.
    old = os.environ.get("PYPY_GC_NURSERY")
    if policy == "off":
        os.environ["PYPY_GC_NURSERY"] = "4M"
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("PYPY_GC_NURSERY", None)
        else:
            os.environ["PYPY_GC_NURSERY"] = old


class StandardPanel(PagePanel):
    def __init__(self, root):
        super().__init__(root)
        source = root / "dreaming"
        manifest = json.loads((source / "manifest.json").read_bytes())
        for name, expected in manifest["files"].items():
            if file_sha(checked_path(source, name)) != expected:
                raise ValueError(f"different Dreaming payload for {name}")
        commands = runtime_commands(source)
        beam = commands["beam"][0]
        beam[beam.index("vm_suite")] = "dreaming"
        cache = {}
        for case in manifest["targets"]:
            key, lang = case["case"], case["runtime"]
            argv, _, executable, _ = commands[lang]
            runtime_sha = self.identity["runtime_sha256"][lang]
            path = checked_path(source, case["input"])
            if path not in cache:
                cache[path] = path.read_bytes()
            data = cache[path]
            if (key in self.targets or file_sha(executable) != runtime_sha
                    or sha256(data).hexdigest() != case["input_sha256"]
                    or file_sha(checked_path(source, case["expected"])) != case["stdout_sha256"]
                    or file_sha(checked_path(source, case["program"])) != case["program_sha256"]):
                raise ValueError(f"changed Dreaming submission {key}")
            for mode in ("default", "off"):
                self.cases[f"{mode}/{key}"] = argv, data, case, runtime_sha
            self.targets.append(key)
        sizes = {}
        if self.identity["policy_supported"]:
            inherited = self.identity["inherited_thp_disable"]
            probe = [commands["pypy"][0][0], "-c", "import gc; print(gc.get_stats()._s.nursery_size)"]
            try:
                for mode in ("default", "off"):
                    with nursery_policy(mode):
                        set_policy(1 if mode == "off" else inherited)
                        sizes[mode] = int(subprocess.check_output(probe, text=True, timeout=60))
                if sizes["default"] <= 0 or sizes["off"] != 4 * 1024 * 1024:
                    raise ValueError(f"unexpected nursery sizes {sizes}")
            except (OSError, ValueError, subprocess.SubprocessError, RuntimeError) as exc:
                self.identity.update(policy_supported=False, policy_error=str(exc))
            finally:
                set_policy(inherited)
        self.identity.update(nursery_bytes=sizes, inherited_nursery_env=os.environ.get("PYPY_GC_NURSERY"),
                             page_guest_sha256=file_sha(root / "page_guest.py"),
                             dreaming_manifest_sha256=file_sha(source / "manifest.json"))

    def run(self, key, rep):
        policy, _ = key.split("/", 1)
        with nursery_policy(policy):
            return super().run(key, rep)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--batch", choices=["gce"])
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    panel = StandardPanel(args.root)
    signal.signal(signal.SIGALRM, timed_out)
    if args.batch:
        if args.out is None or panel.identity["available_affinity"] != [1]:
            raise ValueError("reference process must start pinned to CPU 1")
        args.out.mkdir(exist_ok=True, parents=True)
        with (args.out / "identity.json").open("x") as stream:
            json.dump(panel.identity, stream, sort_keys=True)
        with (args.out / "trials.jsonl").open("x") as stream:
            if panel.identity["policy_supported"]:
                for case, rep, mode in panel.trial["orders"]["gce"]:
                    print(json.dumps(panel.run(f"{mode}/{case}", rep), sort_keys=True), file=stream, flush=True)
    else:
        with HTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8080"))), Handler) as server:
            server.panel = panel
            server.serve_forever()
