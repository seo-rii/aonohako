"""Build an opt-in two-limit panel from the twenty-binding public coin runtime."""
import argparse
import copy
import json
from pathlib import Path
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "gce-v13-coins-size120"
sys.path.insert(0, str(PRIOR))
from prepare_coins120 import encode, ordinary, read_archive, sha, write_guest


def read(name):
    return json.loads((HERE / name).read_bytes())


def candidate(role, public):
    config = json.loads(role)
    key = "AONOHAKO_DURANTE_JUDGE_CASES"
    registry = json.loads(config[key])
    if registry["schema"] != (2 if public else 1) or len(registry["cases"]) != 20:
        raise ValueError("expected the twenty-binding coin role")
    spec = read("protocol.json")
    digest = read("cases.json")[spec["case"]]["input_sha256"]
    template, = (row for row in registry["cases"] if row["problem_id"] == "minimum-coins-pilot" and row["time_ms"] == 48)
    if any(row["stdin_sha256"] == digest for row in registry["cases"]):
        raise ValueError("input is already enrolled")
    for limit in spec["limits_ms"]:
        binding = dict(template, stdin_sha256=digest, time_ms=limit)
        if public:
            binding["confirm_completed_cpu"] = True
        registry["cases"].append(binding)
    config[key] = json.dumps(registry)
    return (json.dumps(config, sort_keys=True, indent=2) + "\n").encode()


def make_plan(previous):
    spec = read("protocol.json")
    fixtures = read("cases.json")
    key, neighbor = spec["case"], spec["neighbor"]
    plan = copy.deepcopy(previous)
    for name, case in fixtures.items():
        plan["inputs"][name] = dict(stdin=case["stdin"], expected_stdout=case["expected_stdout"],
                                    limits_ms=spec["limits_ms"] if name == key else [])
        plan["problem_ids"][name] = plan["problem_ids"]["3610093"]
    cells = [[key, solver, limit, "correct"] for limit in spec["limits_ms"] for solver in spec["submissions"]]
    cells += [[key, solver, spec["ample_ms"], "off-limit"] for solver in spec["submissions"]]
    cells += [[key, "bundles", limit, "off-limit"] for limit in spec["off_limits_ms"]]
    cells.append([neighbor, "bundles", 48, "off-limit"])
    for cell in spec["retained"]:
        if cell not in previous["protocol"]["cells"]:
            raise ValueError("control is missing from the previous public trial")
        cells.append(cell)
    if len(cells) != len({tuple(c) for c in cells}) or len(cells) != 19:
        raise ValueError("unexpected public request panel")
    plan["protocol"]["cells"] = cells
    plan["protocol_sha256"] = sha((HERE / "protocol.json").read_bytes())
    return plan


def build(parent_path, loop_path, destination):
    spec, cases = read("protocol.json"), read("cases.json")
    parent = json.loads((PRIOR / "registration.json").read_bytes())
    if parent["archive_sha256"] != spec["parent_archive_sha256"] or sha(loop_path.read_bytes()) != spec["source_archive_sha256"]:
        raise ValueError("different source study")
    files = read_archive(parent_path, parent)
    key = spec["case"]
    with tarfile.open(loop_path) as src:
        stdin = src.extractfile("inputs/" + key).read()
        expected = json.load(src.extractfile("panel.json"))["expected"][key]
        for name in ("bundles", "residue", "frontier"):
            member = "bin/" + name
            if files[member] != src.extractfile(member).read():
                raise ValueError("standalone and public submissions differ")
    if stdin.decode() != cases[key]["stdin"] or cases[spec["neighbor"]]["stdin"].encode() != stdin + b"\n":
        raise ValueError("different input or neighboring bytes")
    for case in cases.values():
        if sha(case["stdin"].encode()) != case["input_sha256"] or sha(case["expected_stdout"].encode()) != expected or case["stdout_sha256"] != expected:
            raise ValueError("different registered input or answer")
    plan = make_plan(json.loads(files["plan.json"]))
    for role in ("controller", "worker"):
        name = role + "-env.json"
        files[name] = files["size-" + name]
        files["size-" + name] = candidate(files[name], role == "controller")
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        write_guest(folder, destination, plan, files, parent, request_builder=ordinary)
        (HERE / "registration.json").write_bytes((folder / "registration.json").read_bytes())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("parent", "loops", "destination"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    build(args.parent, args.loops, args.destination)
