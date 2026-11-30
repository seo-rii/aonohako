"""Replay native-authoritative short-BFS requests and compare the four registered clocks."""
import argparse
import base64
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tarfile

from prepare import BASE, HERE, encode, plan, protocol, read_archive, request, require, sha
from calibration_support import shared_interpolation
from replay_observe import PUBLIC_MODELS, accuracy, registered_boots, summarize

FREEZE = "ea73f836cc11ffba8fab954934c4b4b3902dbc9e"
REGISTRATION = "c210bf3f57bfc3542a5459afe66535b29714f1c2e02c3653ca8b01a1badbfaa3"
DURANTE_RAW = "e035d38c153d05c9a9f753e15fd178dbb6f4e7288488b809127a67e21ace2c4c"
DURANTE_RESULTS = "0a8a8a723898b4709e583db88deb160beb1043dd5fb3a7bd4067919124e6c091"
HOT_MODELS = ("historical_hot", "shared_offset_hot_allocation")
MODELS = (*PUBLIC_MODELS, *HOT_MODELS)


def registration(payload=None):
    return registered_payload(*plan(), HERE, REGISTRATION, payload)


def registered_payload(p, parent, folder, digest, payload):
    raw = (folder / "registration.json").read_bytes()
    require(sha(raw) == digest, "different public registration")
    reg = json.loads(raw)
    files = {k:parent["payload"][k] for k in ("controller","bin/frontier","guest.py","observe_panel.py")}
    files["plan.json"] = sha(encode(p))
    require(files == reg["payload"] and all(reg[k] == parent[k] for k in ("base_archive_sha256", "base_files"))
            and reg["expected_rows"] == {".":len(p["protocol"]["cells"]) * p["repetitions"] * len(p["arms"])}, "unregistered serving runtime or plan")
    if payload:
        blobs = read_archive(payload, reg)
        artifact = dict(name="Main", mode="exec", data_b64=base64.b64encode(blobs["bin/frontier"]).decode())
        for cell in p["protocol"]["cells"]:
            expected = reg["request_sha256"][json.dumps(cell,separators=(",",":"))]
            require(sha(json.dumps(request(p, cell, artifact)).encode()) == expected, "different public request bytes")
    return p, reg


def standalone_visits(spec):
    cases = spec["cases"]
    visits = profiled_sites(HERE / "evidence/standalone-primary.tar.gz", DURANTE_RAW, cases, (spec["site"],))
    require(all(v == (spec["visits_by_family"][cases[name]["family"]],) for name,v in visits.items()),
            "different branch visit count")
    return {name:v[0] for name,v in visits.items()}


def profiled_sites(path, digest, cases, sites):
    require(sha(path.read_bytes()) == digest, "different standalone primary archive")
    matched = defaultdict(dict)
    with tarfile.open(path) as src:
        for trial in map(json.loads, src.extractfile("output/trials.jsonl")):
            name = trial["graph"]
            if trial["mode"] != "histogram" or name not in cases:
                continue
            case = cases[name]
            raw = src.extractfile(f"output/t{trial['index']:03d}/histogram.json").read()
            report = json.loads(raw)
            require(trial["solver"] == "frontier" and trial["stdout_sha256"] == case["stdout_sha256"] and
                    sha(raw) == trial["histogram_sha256"] and report["complete"] is True and
                    report["pid"] == trial["pid"] and report["cpuid_profile"] == "x86-64-v2" and
                    report["threads"] == report["schema"] == 1, "mismatched standalone receipt")
            counts = {s["offset"]: s["visits"] for s in report["sites"]}
            require(len(counts) == len(report["sites"]) and all(type(k) is int and type(v) is int and
                    k >= 0 and v > 0 for k,v in counts.items()), "invalid standalone branch counts")
            rep = trial["rep"]
            require(rep not in matched[name], "duplicate standalone repetition")
            matched[name][rep] = tuple(counts.get(site, 0) for site in sites)
    require(matched.keys() == cases.keys() and all(set(v) == {0,1} and v[0] == v[1] for v in matched.values()),
            "missing or inconsistent repeated standalone observation")
    return {name:v[0] for name,v in matched.items()}


def forecasts(spec, name, visits):
    case = spec["cases"][name]
    return {m: f["offset_ns"] + f["ns_per_visit"] * visits + f["ns_per_allocated_byte"] * (case["target"] + 1)
            for m, f in spec["prices"].items()}


def verify_durante(folder, spec, visits):
    raw = (folder / "registration.json").read_bytes()
    results = (folder / "results.json").read_bytes()
    require(sha(raw) == spec["durante_registration_sha256"] and sha(results) == DURANTE_RESULTS and
            sha((folder / "evidence/primary/guest.tar.gz").read_bytes()) == DURANTE_RAW, "different Durante source")
    reg = json.loads(raw)
    elf, = [f["sha256"] for f in reg["files"] if f["file"] == "bin/frontier"]
    cells = {c["case"]:c for c in reg["cases"] if c["split"] == "holdout"}
    require(elf == spec["elf_sha256"] and cells.keys() == visits.keys(), "different held-out executable or cases")
    source = json.loads(results)["primary"]
    require(source["executable_sha256"] == elf and source["site"] == spec["site"] and
            {m:source["prices"][m] for m in HOT_MODELS} == spec["prices"], "different selected site or historical prices")
    for item in source["cells"]:
        name = item["case"]
        registered = cells.pop(name)
        require(all(registered[k] == spec["cases"][name][k] for k in ("input_sha256","stdout_sha256","target","scale","family"))
                and visits[name] == item["hottest_site_visits"] and forecasts(spec, name, visits[name]) ==
                {m:item["forecast_ns"][m] for m in HOT_MODELS}, "unmatched public and standalone input or forecast")
    require(not cells, "missing standalone result")


def check_cli(response, sample, expected):
    cli = [sys.executable, "-B", BASE/"replay_observe.py", "--estimate-response", "-"]
    serialized = json.dumps(response).encode()
    require(json.loads(subprocess.check_output(cli, input=serialized)) == expected, "default CLI price differs")
    run = subprocess.run([*cli, "--require-shared-interpolation"], input=serialized, capture_output=True)
    inside = shared_interpolation(sample["cycles_x16"], sample["bytes"])
    if inside:
        require(run.returncode == 0 and json.loads(run.stdout) == expected and not run.stderr, "strict CLI price differs")
    else:
        require(run.returncode == 2 and not run.stdout and b"outside the shared calibration hull" in run.stderr,
                "CLI accepted extrapolation or reported a different error")
    return inside


def support_summary(cells):
    inside = [c for c in cells if c["complete"] and all(r["shared_interpolation"] for r in c["observation_samples"])]
    samples = [r for c in cells for r in c["observation_samples"] if "forecast_ns" in r]
    return dict(complete_receipts=len(samples), inside_receipts=sum(r["shared_interpolation"] for r in samples),
                inside_cells=len(inside), accuracy=accuracy(inside, ("shared",))["shared"])


def public_boots(p, reg, evidence, freeze, previous):
    hosts = json.loads((evidence / "infrastructure.json").read_bytes())
    older = [old for path in previous for old in json.loads((path / "infrastructure.json").read_bytes()).values()]
    for host in hosts.values():
        for k in ("boot_sha256","instance_id","boot_disk_id"):
            require(all(old[k] != host[k] for old in older), "reused reference guest")
        copies, cleaned = host["independent_downloads"], host["independent_cleanup"]
        require(all(copies[k] == host["raw_sha256"] for k in ("first_sha256","second_sha256","remote_sha256")) and
                cleaned["instances"] == cleaned["disks"] == 404 and cleaned["key_absent"] is True,
                "different independently captured data or cleanup")
    yield from registered_boots(p, reg, evidence, freeze)


def price_samples(p, paired, rows, executable_prices):
    for r in rows:
        name, solver = r["cell"]
        sample = paired[name, solver, r["rep"], r["arm"]]
        if r["arm"] != "observe" or "forecast_ns" not in sample:
            continue
        expected = dict(authority="diagnostic_only", model_reference=p["durante_freeze"], forecast_ns=sample["forecast_ns"])
        sample["shared_interpolation"] = check_cli(r["result"], sample, expected)
        sample["forecast_ns"].update(executable_prices[name])


def replay(payload=None, durante=None):
    p, reg = registration(payload)
    spec = protocol()
    visits = standalone_visits(spec)
    if durante is not None:
        verify_durante(durante, spec, visits)
    evidence = HERE / "evidence"
    executable_prices = {name:forecasts(spec, name, n) for name,n in visits.items()}
    boots = {}
    for phase, paired, rows in public_boots(p, reg, evidence, FREEZE, [BASE / "evidence"]):
        price_samples(p, paired, rows, executable_prices)
        boot = summarize(p, paired, MODELS)
        boot["shared_interpolation"] = support_summary(boot["cells"])
        for cell in boot["cells"]:
            name = cell["case"]
            case = spec["cases"][name]
            cell.update(family=case["family"], scale=case["scale"], visits=visits[name], allocated_bytes=case["target"] + 1)
        boots[phase] = boot
    return dict(requests=sum(sum(b["request_counts"].values()) for b in boots.values()), boots=boots)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload", type=Path)
    cli.add_argument("--durante", type=Path, metavar="FRONTIER_SHORT_CLOCK_DIR")
    cli.add_argument("--verify",action="store_true")
    args=cli.parse_args()
    result = replay(args.payload, args.durante)
    if args.verify:
        require(result == json.loads((HERE/"results.json").read_bytes()), "published results differ")
        print("Verified", result["requests"], "ordinary requests and the two independent site profiles per holdout.")
    else:
        sys.stdout.buffer.write(encode(result))
