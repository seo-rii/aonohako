"""Audit each newly enrolled request in three published on-CPU judging studies."""
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys
import tarfile


HERE = Path(__file__).resolve().parent
PANELS = ("gce-v13-coins-size120", "gce-v13-coin-loop-boundary", "gce-v13-inversions-203")
ARMS = ("native", "baseline", "candidate")
TLE = "Time Limit Exceeded"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def enrolled(panel, protocol):
    if panel == PANELS[0]:
        return product(protocol["sizes"], protocol["submissions"], [protocol["limits_ms"]["nominal"]])
    if panel == PANELS[1]:
        return product([protocol["case"]], protocol["submissions"], protocol["limits_ms"])
    solvers = protocol["direct"] + protocol["former_false_timeouts"] + protocol["slow"] + list(protocol["novel"])
    return product([protocol["case"]], solvers, [protocol["limit_ms"]])


def first_verdict(result, limit_ms):
    """Recover an observed first decision; a v1 receipt records only a stopped prefix."""
    confirmation = result.get("work_measurement_confirmation")
    if confirmation is None:
        j = result["work_measurement_judgment"]
        require(j["state"] == "complete" and j["nominal_time_ms"] == limit_ms and
                result["verdict_source"] == "durante_judge" and j["verdict"] == result["status"],
                "incomplete direct decision")
        return "direct", j["verdict"]
    require(confirmation["clock"]["budget"] == limit_ms * 1_000_000, "different work budget")
    if confirmation["version"] == 1:
        require(confirmation["termination_source"] == "durante_work_clock", "unexpected early termination")
        return "stopped_at_work_limit", TLE
    require(confirmation["version"] == 2 and confirmation["reason"] == "completed_cpu_exceeds_nominal" and
            confirmation["nominal_time_ns"] == limit_ms * 1_000_000, "unexpected completion confirmation")
    return "completed_then_confirmed", confirmation["measured_verdict"]


def repeat_native(result, limit_ms):
    # Trial policy: confirm all CPU timeouts and all completions consuming >=90% of the limit.
    return result["status"] == TLE or result["cpu_time_ns"] * 10 >= 9 * limit_ms * 1_000_000


def samples(folder, phase, cells):
    load = lambda name: json.loads((folder / name).read_bytes())
    reg = load("registration.json")
    infra = load("evidence/infrastructure.json")[phase]
    raw = folder / "evidence" / (phase + ".tar.gz")
    require(sha256(raw.read_bytes()).hexdigest() == infra["raw_sha256"], "archive digest mismatch")
    with tarfile.open(raw) as a:
        platform = json.load(a.extractfile("output/platform.json"))
        require(platform["phase"] == phase and platform["boot_sha256"] == infra["boot_sha256"] and
                platform["affinity"] == [1] and platform["siblings"] == "1", "unexpected CPU or boot")
        traces = dict(map(json.loads, a.extractfile("output/exec-trace.txt")))
        rows = list(map(json.loads, a.extractfile("output/trials.jsonl")))
    require(len(rows) == reg["expected_rows"]["."] and [r["index"] for r in rows] == list(range(len(rows))),
            "raw journal count or index mismatch")
    triples = {(*cell, rep): {} for cell in cells for rep in range(3)}
    for r in rows:
        cell = tuple(r["cell"])
        if cell not in cells:
            continue
        arm = r["arm"]
        body = reg["request_sha256"][json.dumps(cell, separators=(",", ":"))]
        require(arm == r["endpoint"] and arm in ARMS and body == r["request_sha256"], "unmatched request")
        lines = [line for line in traces[r["index"]] if "filename=/opt/durante/" in line or "/box/Main " in line]
        require(lines and all("[001]" in line for line in lines), "off-CPU target exec")
        measured = sum("filename=/opt/durante/dynamorio/bin64/drrun " in line for line in lines)
        direct = sum("/box/Main " in line for line in lines)
        confirmation = "work_measurement_confirmation" in r["result"]
        expected = (1, int(confirmation)) if arm == "candidate" else (0, 1)
        require((measured, direct) == expected, "launch and receipt disagree")
        group = triples[(*cell, r["rep"])]
        require(arm not in group and r["elapsed_ns"] > 0, "duplicate or invalid request")
        group[arm] = r
    require(all(set(g) == set(ARMS) for g in triples.values()), "missing control or candidate")
    return triples, platform["boot_sha256"]


def summarize(groups):
    counts, durations = Counter(), Counter()
    outcomes, routes, changes = Counter(), Counter(), Counter()
    per_cell = {}
    for (name, solver, ms, label, rep), group in groups:
        n = group["native"]["result"]
        b = group["baseline"]["result"]
        c = group["candidate"]["result"]
        observed = n["status"]
        route, first = first_verdict(c, ms)
        routes[route] += 1
        counts["paired_trials"] += 1
        counts["native_controls_disagree"] += observed != b["status"]
        counts["guarded_disagrees_native"] += observed != c["status"]
        counts["first_disagrees_native"] += first != observed
        if first != observed:
            changes[first + " -> " + observed] += 1
        outcomes[observed] += 1
        redo = repeat_native(n, ms)
        counts["native_confirmation_requested"] += redo
        counts["native_confirmation_split"] += redo and b["status"] != observed
        for arm in ARMS:
            durations[arm] += group[arm]["elapsed_ns"]
        durations["native_with_selected_repeat"] += group["native"]["elapsed_ns"] + (group["baseline"]["elapsed_ns"] if redo else 0)
        per_cell.setdefault((name, solver, ms, label), set()).update((observed, b["status"]))
    counts["distinct_cells"] = len(per_cell)
    counts["cells_with_mixed_native_verdicts"] = sum(len(v) > 1 for v in per_cell.values())
    return dict(counts=dict(counts), native_verdicts=dict(outcomes), measured_routes=dict(routes),
                first_disagreements=dict(changes), caller_ns=dict(durations),
                caller_ratio_to_native={arm: t / durations["native"] for arm, t in durations.items()})


def replay():
    report, all_groups, boots = {}, [], set()
    for panel in PANELS:
        folder = HERE.parent / panel
        protocol = json.loads((folder / "protocol.json").read_bytes())
        cells = {(*row, "correct") for row in enrolled(panel, protocol)}
        phase_data = {}
        for phase in ("primary", "repeat"):
            triples, boot = samples(folder, phase, cells)
            require(boot not in boots, "boot reused across phases or panels")
            boots.add(boot)
            phase_data[phase] = summarize(triples.items())
            all_groups.extend(triples.items())
        report[panel] = phase_data
    return dict(panels=report, overall=summarize(all_groups))


if __name__ == "__main__":
    rendered = json.dumps(replay(), indent=2, sort_keys=True) + "\n"
    if sys.argv[1:] == ["--verify"]:
        require(rendered == (HERE / "results.json").read_text(), "committed report differs")
        print("Verified 180 enrolled triples across three panels and six independent boots.")
    elif sys.argv[1:]:
        raise SystemExit("usage: replay.py [--verify]")
    else:
        print(rendered, end="")
