"""Extend the #230 package with the three coin inputs measured in Durante #161."""
import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "gce-v13-paths-size39"
sys.path.insert(0, str(PRIOR))
from prepare_size import encode, ordinary, read_archive, sha, write_guest


def read(name):
    return json.loads((HERE / name).read_bytes())


def candidate(role, cases, public):
    config = json.loads(role)
    key = "AONOHAKO_DURANTE_JUDGE_CASES"
    registry = json.loads(config[key])
    if registry["schema"] != (2 if public else 1) or len(registry["cases"]) != 17:
        raise ValueError("unexpected #230 role")
    template, = [r for r in registry["cases"] if r["problem_id"] == "minimum-coins-pilot" and r["time_ms"] == 48]
    for case in cases.values():
        row = dict(template, stdin_sha256=case["input_sha256"], time_ms=120)
        if public:
            row["confirm_completed_cpu"] = True
        registry["cases"].append(row)
    config[key] = json.dumps(registry)
    return (json.dumps(config, sort_keys=True, indent=2) + "\n").encode()


def make_plan(previous, greedy_sha):
    plan = copy.deepcopy(previous)
    spec, cases = read("protocol.json"), read("cases.json")
    cells = []
    for key in spec["sizes"]:
        case = cases[key]
        plan["inputs"][key] = dict(stdin=case["stdin"], expected_stdout=case["expected_stdout"], limits_ms=[120])
        plan["problem_ids"][key] = plan["problem_ids"]["3610093"]
        for solver in spec["submissions"]:
            cells += [[key, solver, 120, "correct"], [key, solver, 1000, "off-limit"]]
    cells += [["coins-large", "bundles", ms, "off-limit"] for ms in (119, 80)]
    cells += [c for c in previous["protocol"]["cells"] if not c[0].startswith("paths-")]
    cells += [[key, "radix", 39, "correct"] for key in ("paths-small", "paths-medium", "paths-large")]
    cells += [["3610093", "bundles", 48, "correct"]]
    if len({tuple(c) for c in cells}) != len(cells):
        raise ValueError("duplicate public request")
    plan["protocol"]["cells"] = cells
    plan["binaries"]["greedy"] = greedy_sha
    plan["protocol_sha256"] = sha((HERE / "protocol.json").read_bytes())
    return plan


def build(parent_path, size_path, destination):
    spec, cases = read("protocol.json"), read("cases.json")
    parent = json.loads((PRIOR / "registration.json").read_bytes())
    if parent["archive_sha256"] != spec["parent_archive_sha256"] or sha(size_path.read_bytes()) != spec["size_archive_sha256"]:
        raise ValueError("different source study")
    files = read_archive(parent_path, parent)
    with tarfile.open(size_path) as src:
        panel = json.load(src.extractfile("panel.json"))
        for key, case in cases.items():
            stdin = src.extractfile("inputs/" + key).read()
            if (stdin != case["stdin"].encode() or sha(stdin) != case["input_sha256"] or
                    panel["expected"][key] != sha(case["expected_stdout"].encode()) or panel["expected"][key] != case["stdout_sha256"]):
                raise ValueError("different input or expected answer")
        for solver in ("bundles", "residue"):
            if src.extractfile("bin/" + solver).read() != files["bin/" + solver]:
                raise ValueError("changed reference submission")
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        target = folder / "greedy"
        subprocess.run(["g++", "-std=c++20", "-O2", "-pipe", "-static", "-s", "-Wl,--build-id=none",
                        str(HERE / "greedy.cpp"), "-o", str(target)], check=True)
        for case in cases.values():
            actual = subprocess.check_output([str(target)], input=case["stdin"], text=True)
            if actual != case["incorrect_stdout"] or actual == case["expected_stdout"]:
                raise ValueError("different greedy solution")
        files["bin/greedy"] = target.read_bytes()
        plan = make_plan(json.loads(files["plan.json"]), sha(files["bin/greedy"]))
        for role in ("controller", "worker"):
            name = role + "-env.json"
            files[name] = files["size-" + name]
            files["size-" + name] = candidate(files[name], cases, role == "controller")
        write_guest(folder, destination, plan, files, parent, request_builder=ordinary)
        (HERE / "registration.json").write_bytes((folder / "registration.json").read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("parent", "sizes", "destination"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    build(args.parent, args.sizes, args.destination)
