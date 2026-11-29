"""Rebuild the three-role HTTP payload from the registered #229 and Durante size archives."""
import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "gce-v13-runtime-error-boundary"
sys.path.insert(0, str(HERE.parent / "gce-v13-paths-pilot"))
from prepare_pilot import encode, read_archive, sha, write_guest
sys.path.insert(0, str(HERE.parent / "gce-v13-dynamic-connectivity"))
for study in ("gce-v13-completed-successor", "gce-v13-shared-three-problems", "gce-v13-shared-graph-edit"):
    sys.path.append(str(HERE.parent / study))
from dc_panel import ordinary


def read(name):
    return json.loads((HERE / name).read_bytes())


def roles(previous, cases, public):
    config = json.loads(previous)
    registry = json.loads(config["AONOHAKO_DURANTE_JUDGE_CASES"])
    if registry["schema"] != (2 if public else 1) or len(registry["cases"]) != 14:
        raise ValueError("unexpected original case registry")
    template = next(r for r in registry["cases"] if r["problem_id"] == "shortest-paths-pilot" and r["time_ms"] == 22)
    for row in cases.values():
        entry = dict(template, stdin_sha256=row["input_sha256"], time_ms=39)
        if public:
            entry["confirm_completed_cpu"] = True
        registry["cases"].append(entry)
    config["AONOHAKO_DURANTE_JUDGE_CASES"] = json.dumps(registry)
    return (json.dumps(config, sort_keys=True, indent=2) + "\n").encode()


def make_plan(old, incorrect_elf, spec, cases):
    plan = copy.deepcopy(old)
    registered = [[key, name, ms, "correct"] for key, ms, name, _, _ in old["retained"]]
    registered += [[key, "block_jumps", 96, "correct"] for key in old["successor_keys"]]
    registered += [[key, "rollback", 64, "correct"] for key in old["dc_keys"]]
    if len(registered) != 14:
        raise ValueError("retained scope count")
    targets = []
    for key in spec["sizes"]:
        plan["inputs"][key] = dict(stdin=cases[key]["stdin"], expected_stdout=cases[key]["expected_stdout"], limits_ms=[39])
        plan["problem_ids"][key] = old["problem_ids"]["20011"]
        for solver in spec["submissions"]:
            targets.extend([[key, solver, 39, "correct"], [key, solver, 1000, "off-limit"]])
    controls = [["paths-large", "block8", 40, "off-limit"],
                ["linear", "pointer_off_by_one", 96, "wrong-submission"],
                ["dc-ordered", "component_scan", 64, "correct"],
                ["permuted", "pointer_nonzero", 96, "correct"],
                ["linear", "block_jumps_nonzero", 96, "correct"]]
    plan["protocol"]["cells"] = targets + registered + controls
    plan["binaries"]["hop_count"] = incorrect_elf
    plan["protocol_sha256"] = sha((HERE / "protocol.json").read_bytes())
    return plan


def build(parent_path, size_path, destination):
    spec, cases = read("protocol.json"), read("cases.json")
    parent = json.loads((PRIOR / "registration.json").read_bytes())
    if parent["archive_sha256"] != spec["parent_archive_sha256"] or sha(size_path.read_bytes()) != spec["size_archive_sha256"]:
        raise ValueError("unexpected source panel")
    files = read_archive(parent_path, parent)
    with tarfile.open(size_path) as size:
        reference = json.load(size.extractfile("panel.json"))
        for name, case in cases.items():
            data = size.extractfile("inputs/" + name).read()
            if (data != case["stdin"].encode() or sha(data) != case["input_sha256"] or
                    sha(case["expected_stdout"].encode()) != reference["expected"][name] or
                    case["stdout_sha256"] != reference["expected"][name]):
                raise ValueError("different reference input or answer")
        for name in ("bin/block8", "bin/radix"):
            if files[name] != size.extractfile(name).read():
                raise ValueError("solver changed between studies")
    if sha(files["bin/re-controller"]) != spec["public_controller_sha256"]:
        raise ValueError("wrong corrected public controller")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        target = folder / "hop_count"
        subprocess.run(["g++", "-std=c++20", "-O2", "-pipe", "-static", "-s", "-Wl,--build-id=none",
                        str(HERE / "hop_count.cpp"), "-o", str(target)], check=True)
        for row in cases.values():
            proc = subprocess.run([str(target)], input=row["stdin"], text=True, capture_output=True, check=True)
            if proc.stdout != row["incorrect_stdout"] or proc.stdout == row["expected_stdout"]:
                raise ValueError("incorrect submission output differs from unweighted path oracle")
        files["bin/hop_count"] = target.read_bytes()
        plan = make_plan(json.loads(files["plan.json"]), sha(files["bin/hop_count"]), spec, cases)
        for role in ("controller", "worker"):
            name = role + "-env.json"
            files["size-" + name] = roles(files[name], cases, role == "controller")
        guest = files["guest.py"]
        edits = {b"from exit_panel import environment_for": b"from paths_roles import environment_for",
                 b'api.server(fixed if arm=="candidate" else controller,port+1': b'api.server(fixed,port+1',
                 b'host["after"]=cpu()': b'host["public_controller_sha256"]=plan["corrected_controller"]\n    host["after"]=cpu()'}
        for source, replacement in edits.items():
            if guest.count(source) != 1:
                raise ValueError("unexpected #229 guest")
            guest = guest.replace(source, replacement)
        compile(guest, "guest.py", "exec")
        files["guest.py"] = guest
        files["paths_roles.py"] = (HERE / "paths_roles.py").read_bytes()
        write_guest(folder, destination, plan, files, parent, request_builder=ordinary)
        (HERE / "registration.json").write_bytes((folder / "registration.json").read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("parent", "sizes", "destination"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    build(args.parent, args.sizes, args.destination)
