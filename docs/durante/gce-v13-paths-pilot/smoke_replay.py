"""Check whether the final exported operator configurations work on a third pinned guest."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import tarfile

from pilot_panel import schedule
from prepare_pilot import HERE, REPO, read_archive, sha
from replay_pilot import AC, TLE, WA, cell_key, read, receipt_route, require
from smoke_prepare import exported, select


def expected(result, cell):
    size, solver, _, mode = cell
    nominee = result["nominees"][size]
    if mode == "tight":
        return "native", {TLE}
    if mode == "unregistered":
        return "native", {AC}
    if not nominee["qualified"]:
        return "native", {WA if mode == "wrong" else AC}
    if solver == "radix":
        return "direct", {WA if mode == "wrong" else AC}
    observed = nominee["solvers"][solver]
    return ("confirmed" if observed["routes"].get("confirmed") else "direct"), set(observed["native_controls"])


def replay(payload=None):
    folder = HERE / "smoke"
    reg, plan = (read(folder / name) for name in ("registration.json", "plan.json"))
    parent, original = read(HERE / "registration.json"), read(HERE / "plan.json")
    previous = read(HERE / "results.json")
    exports = {role: sha(exported(role)) for role in ("controller", "worker")}
    cells = select(original, previous)
    protocol = dict(original["protocol"], arms=["candidate"], cells=cells, repetitions=2)
    require(plan == dict(original, protocol=protocol, exports=exports) and
            all(reg["payload"][role + "-env.json"] == digest for role, digest in exports.items()) and
            sha((folder / "plan.json").read_bytes()) == reg["payload"]["plan.json"] and
            all(reg[k] == parent[k] for k in ("base_files", "base_archive_sha256")) and
            reg["request_sha256"] == {cell_key(c): parent["request_sha256"][cell_key(c)] for c in cells},
            "different plan, exported settings, submissions or ordinary request bytes")
    if payload:
        read_archive(payload, reg)
    evidence = HERE / "evidence"
    host = read(evidence / "export-smoke.json")
    history = read(evidence / "infrastructure.json")
    require(all(host[k] and all(h[k] != host[k] for h in history.values()) for k in
                ("boot_sha256", "instance_id", "boot_disk_id")), "guest reused")
    registered = subprocess.check_output(["git", "show", host["registration_commit"] + ":" +
                                          (folder / "registration.json").relative_to(REPO).as_posix()], cwd=REPO)
    archive = evidence / "export-smoke.tar.gz"
    platform, cleanup = host["platform"], host["cleanup"]
    require(registered == (folder / "registration.json").read_bytes() and host["exit"] == 0 and
            host["archive_sha256"] == reg["archive_sha256"] and host["base_archive_sha256"] == reg["base_archive_sha256"] and
            host["raw_sha256"] == sha(archive.read_bytes()) and cleanup["instance_http"] == cleanup["boot_disk_http"] == 404
            and cleanup["key_removed"] and platform["cpu_platform"] == "AMD Milan" and platform["machine_type"] == "n2d-standard-4"
            and platform["threads_per_core"] == 1 and not platform["external_ip"] and not platform["service_account"]
            and platform["disk_auto_delete"], "registration, raw journal, platform or cleanup mismatch")
    with tarfile.open(archive) as source:
        actual = json.load(source.extractfile("output/platform.json"))
        rows = list(map(json.loads, source.extractfile("output/trials.jsonl")))
        windows = list(map(json.loads, source.extractfile("output/exec-trace.txt")))
    require(actual["boot_sha256"] == host["boot_sha256"] and actual["phase"] == "primary" and actual["affinity"] == [1]
            and actual["cpuset"] == actual["siblings"] == "1" and actual["controller_sha256"] == reg["payload"]["controller"]
            and actual["plan_sha256"] == reg["payload"]["plan.json"] and len(rows) == reg["expected_rows"]["."],
            "guest placement, executable or schedule mismatch")
    outcomes = []
    counts = Counter()
    for i, (row, (idx, events), (rep, cell, arm)) in enumerate(zip(rows, windows, schedule(plan, "primary"), strict=True)):
        require(i == idx == row["index"] and row["rep"] == rep and row["cell"] == cell and row["arm"] == arm and
                row["request_sha256"] == reg["request_sha256"][cell_key(cell)], "different request or execution order")
        outcome = receipt_route(plan, cell, arm, row["result"], row["stdout"], events)
        route, statuses = expected(previous, cell)
        matches = outcome["route"] == route and outcome["verdict"] in statuses
        outcomes.append(dict(rep=rep, cell=cell, expected_route=route, expected_statuses=sorted(statuses), **outcome,
                             matches=matches))
        counts[outcome["route"]] += 1
    return dict(passes=all(r["matches"] for r in outcomes), http_requests=len(rows),
                target_executions=len(rows) + counts["confirmed"], routes=counts, outcomes=outcomes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == read(HERE / "smoke/results.json"), "different published smoke results")
        require(result["passes"], "one or more exported cases returned an unexpected route or verdict")
        print(f"Verified {result['http_requests']} ordinary requests using the two final exported configurations.")
    else:
        print(json.dumps(result, indent=2))
