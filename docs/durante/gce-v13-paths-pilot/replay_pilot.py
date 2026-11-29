"""Replay the registered graph pilot before exporting exact nominal judge cases."""
import argparse
import base64
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "gce-v13-paths-confirm"
for parent in (PREVIOUS, HERE.parent / "gce-v13-coin-live", HERE.parent / "gce-v13-edit-live"):
    sys.path.append(str(parent))
from confirm_panel import attempts
from receipt_checks import checks, require

AC, WA, TLE = "Accepted", "Wrong Answer", "Time Limit Exceeded"
PHASES = ("primary", "repeat")
REGISTRY = "AONOHAKO_DURANTE_JUDGE_CASES"
AUTO = "AONOHAKO_DURANTE_JUDGE_AUTO"
CONFIRM = "AONOHAKO_DURANTE_JUDGE_AUTO_CONFIRM_TIMEOUT"
FREEZE = "686e096cfb65c0de74ec55773d69e655a7e7a375"
REGISTRATION_SHA256 = "934cc2bffc462cca772c0db45d99dc00ce038024af27f2a693a5ebfc211b9b42"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def cell_key(cell):
    return json.dumps(cell, separators=(",", ":"))


def registered(payload):
    from prepare_pilot import derive

    return check_registration(HERE, REGISTRATION_SHA256, payload, *derive())


def check_registration(folder, digest, payload, plan, parent, *, request_builder=None, generated_plan=None):
    reg = read(folder / "registration.json")
    files = reg["payload"]
    plan_bytes = (folder / "plan.json").read_bytes() if generated_plan is None else generated_plan
    require(sha((folder / "registration.json").read_bytes()) == digest and
            plan == json.loads(plan_bytes) and sha(plan_bytes) == files["plan.json"] and
            all(reg[key] == parent[key] for key in ("base_files", "base_archive_sha256")) and
            sha((HERE / "pilot_panel.py").read_bytes()) == files["pilot_panel.py"] and
            files["controller"] == plan["protocol"]["controller_sha256"], "different pilot registration")
    require(set(reg["request_sha256"]) == {cell_key(cell) for cell in plan["protocol"]["cells"]},
            "incomplete registered request digests")
    if payload is not None:
        if request_builder is None:
            from pilot_panel import ordinary as request_builder

        require(sha(payload.read_bytes()) == reg["archive_sha256"], "different overlay")
        with tarfile.open(payload) as src:
            blobs = {name: src.extractfile(name).read() for name in files}
            require(sorted(src.getnames()) == sorted(files) and
                    {name: sha(blob) for name, blob in blobs.items()} == files, "registered file hashes")
        for cell in plan["protocol"]["cells"]:
            solver = cell[1]
            binary = blobs["bin/" + solver]
            require(sha(binary) == plan["binaries"][solver], "different contestant")
            artifact = dict(name="Main", mode="exec", data_b64=base64.b64encode(binary).decode())
            body = request_builder(plan, cell, artifact)
            require(not any(key.startswith("work_measurement") for key in body) and
                    sha(json.dumps(body).encode()) == reg["request_sha256"][cell_key(cell)],
                    "different ordinary request")
    return plan, reg


def first_attempt(receipt, model, nominal_ms, raw_ms):
    require(receipt["version"] == 1 and receipt["termination_source"] in
            ("durante_work_clock", "durante_work_clock_final"), "unverified confirmation source")
    clock = receipt["clock"]
    require(clock["version"] == 1 and clock["metric"] == "model_weighted_nanoseconds_v1" and
            clock["budget"] == nominal_ms * 1_000_000 and clock["model_binding"] == model["binding"] and
            clock["state"] == "observed", "confirmation does not match the nominal clock")
    counts = [clock["progress"][key] for key in ("instructions", "movs_bytes", "stos_bytes")]
    require(all(type(n) is int and 0 <= n < 2**64 for n in counts) and
            clock["progress"].get("overflow_mask", 0) == 0, "invalid pilot counters")
    policy = model["policy"]
    price = counts[0] * policy["instruction_ns_numerator"] + sum(counts[1:]) * policy["rep_byte_ns_numerator"]
    require(price > clock["budget"] * policy["ns_denominator"], "weighted prefix did not strictly cross")
    cpu = receipt["raw_cpu_time_ns"]
    require(type(cpu) is int and 0 < cpu <= raw_ms * 1_000_000, "missing first-attempt target CPU")
    return cpu


def receipt_route(plan, cell, arm, response, stdout, events, *, allow_timeout_prefix=False, check_first=first_attempt, solver_stdout=None):
    size, _, ms, mode = cell
    calls = attempts(events)
    oracle = plan["inputs"][size]["expected_stdout"]
    expected = plan["protocol"]["wrong_expected_stdout"] if mode == "wrong" else oracle
    actual_output = oracle if solver_stdout is None else solver_stdout
    timeout_output = actual_output.startswith(stdout) if allow_timeout_prefix else stdout == ""
    require(response["status"] in (AC, WA, TLE) and (stdout == actual_output or (response["status"] == TLE and timeout_output)),
            "unexpected solver output or public verdict")
    sample = dict(limit_ms=ms, stdout_sha256=sha(stdout.encode()))
    measured_arm = arm != "native" and arm in plan["models"]
    require(arm == "native" or measured_arm, "unregistered candidate arm")
    model = plan["models"][arm] if measured_arm else None
    meta = response.get("work_measurement_confirmation")
    cpu = None
    if calls == ["measured", "native"]:
        require(measured_arm and meta is not None, "unverified native confirmation")
        cpu = check_first(meta, model, ms, plan["protocol"]["raw_limits"]["cpu_time_ms"])
        route = "confirmed"
    else:
        require("work_measurement_confirmation" not in response, "unsolicited first-attempt receipt")
        if calls == ["measured"]:
            require(measured_arm, "metered control")
            frozen = dict(policy=model["policy"], model_binding=model["binding"], runtime_options_id=plan["runtime_options_id"])
            checks.check_judge(dict(sample, receipt=response), frozen, {"installed_files": plan["runtime"]["files"]},
                               sha(expected.encode()))
            require(response["work_measurement"]["installation"]["source_commit"] == plan["runtime"]["upstream"],
                    "unexpected measured runtime source")
            route = "direct"
        else:
            require(calls == ["native"], "unexpected target sequence")
            route = "native"
    if route != "direct":
        native = dict(response)
        native.pop("work_measurement_confirmation", None)
        checks.check_native(dict(sample, receipt=native), sha(expected.encode()))
        require(response.get("score") is None, "native score changed")
    return dict(route=route, verdict=response["status"], first_cpu_ns=cpu, final_cpu_ns=response["cpu_time_ns"])


def collect(plan, reg, *, folder=HERE, previous=PREVIOUS, freeze=FREEZE, allow_timeout_prefix=False, receipt_verifier=receipt_route):
    from pilot_panel import schedule

    hosts = read(folder / "evidence/infrastructure.json")
    require(set(hosts) == set(PHASES), "expected two independent guests")
    previous = list(read(previous / "evidence/infrastructure.json").values())
    for field in ("instance_id", "boot_disk_id", "boot_sha256"):
        ids = [item[field] for item in [*hosts.values(), *previous]]
        require(all(ids) and len(set(ids)) == len(ids), "reused instance, disk or boot")
    pairs = defaultdict(dict)
    for phase in PHASES:
        host = hosts[phase]
        archive = folder / "evidence" / (phase + ".tar.gz")
        platform, cleanup = host["platform"], host["cleanup"]
        require(host["exit"] == 0 and host["registration_commit"] == freeze and
                sha(archive.read_bytes()) == host["raw_sha256"] and host["archive_sha256"] == reg["archive_sha256"] and
                host["base_archive_sha256"] == reg["base_archive_sha256"] and platform["cpu_platform"] == "AMD Milan" and
                platform["machine_type"] == "n2d-standard-4" and platform["threads_per_core"] == 1 and
                not platform["external_ip"] and not platform["service_account"] and platform["disk_auto_delete"] and
                cleanup["instance_http"] == cleanup["boot_disk_http"] == 404 and cleanup["key_removed"],
                "guest identity, payload or cleanup mismatch")
        with tarfile.open(archive) as src:
            actual = json.load(src.extractfile("output/platform.json"))
            rows = list(map(json.loads, src.extractfile("output/trials.jsonl")))
            windows = list(map(json.loads, src.extractfile("output/exec-trace.txt")))
        require(actual["boot_sha256"] == host["boot_sha256"] and actual["phase"] == phase and actual["affinity"] == [1] and
                actual["cpuset"] == actual["siblings"] == "1" and actual["controller_sha256"] == reg["payload"]["controller"] and
                actual["plan_sha256"] == reg["payload"]["plan.json"], "guest CPU or binary mismatch")
        require(len(rows) == reg["expected_rows"]["."], "incomplete guest journal")
        for i, (row, (idx, events), (rep, cell, arm)) in enumerate(zip(rows, windows, schedule(plan, phase), strict=True)):
            require(row["index"] == idx == i and row["rep"] == rep and row["arm"] == arm and row["cell"] == cell and
                    row["request_sha256"] == reg["request_sha256"][cell_key(cell)] and
                    type(row["elapsed_ns"]) is int and row["elapsed_ns"] > 0, "different request, order or timing")
            group = pairs[(phase, rep, *cell)]
            require(arm not in group, "duplicate arm")
            group[arm] = receipt_verifier(plan, cell, arm, row["result"], row["stdout"], events,
                                       allow_timeout_prefix=allow_timeout_prefix)
            group[arm]["elapsed_ns"] = row["elapsed_ns"]
    expected_arms = set(plan["protocol"]["arms"])
    require(all(set(arms) == expected_arms for arms in pairs.values()), "missing scheduled public arm")
    return pairs


def outcomes_by_route(candidates):
    counts = defaultdict(Counter)
    for item in candidates:
        counts[item["route"]][item["verdict"]] += 1
    return {route: dict(verdicts) for route, verdicts in counts.items()}


def qualify(plan, pairs):
    protocol = plan["protocol"]
    require(protocol["repetitions"] == 3 and protocol["arms"] == ["native", "candidate"], "changed trial design")
    expected = {(phase, rep, *cell) for phase in PHASES for rep in range(3) for cell in protocol["cells"]}
    require(set(pairs) == expected and all(set(v) == {"native", "candidate"} for v in pairs.values()),
            "incomplete paired panel")
    summaries = {size: dict(failures=[], solvers={}) for size in protocol["nominees"]}
    global_failures = []
    for size, solver, ms, mode in protocol["cells"]:
        samples = [(phase, pairs[phase, rep, size, solver, ms, mode]) for phase in PHASES for rep in range(3)]
        native = [pair["native"]["verdict"] for _, pair in samples]
        candidate = [pair["candidate"] for _, pair in samples]
        routes = [r["route"] for r in candidate]
        same = [r["verdict"] == n for r, n in zip(candidate, native, strict=True)]
        summary = summaries[size]
        if mode == "correct":
            mixed = len(set(native)) > 1
            if not all(route in ("confirmed", "direct") for route in routes):
                summary["failures"].append(f"{solver}: registered request used native-only route")
            if mixed and any(route != "confirmed" for route in routes):
                summary["failures"].append(f"{solver}: issued a direct verdict on mixed native controls")
            if any(r["route"] == "direct" and (not agreement or r["verdict"] != AC)
                   for r, agreement in zip(candidate, same, strict=True)):
                summary["failures"].append(f"{solver}: incorrect direct decision")
            if not mixed and not all(same):
                summary["failures"].append(f"{solver}: disagreement on stable native controls")
            disagreements = [phase for (phase, _), r, match in zip(samples, candidate, same, strict=True)
                             if r["route"] == "confirmed" and not match]
            summary["solvers"][solver] = dict(native_confirmation_disagreements=dict(Counter(disagreements)),
                                              native_controls=dict(Counter(native)), candidate_outcomes=outcomes_by_route(candidate),
                                              routes=dict(Counter(routes)),
                                              agreements=sum(same), independent_pairs=len(same))
        elif mode == "wrong":
            if any(n != WA or r["verdict"] != WA or r["route"] not in ("confirmed", "direct")
                   for n, r in zip(native, candidate, strict=True)):
                summary["failures"].append(f"{solver}: wrong-output control failed")
        else:
            wanted = {"tight": ("confirmed", TLE), "unregistered": ("native", AC)}[mode]
            if any((r["route"], r["verdict"]) != wanted or n != wanted[1]
                   for n, r in zip(native, candidate, strict=True)):
                global_failures.append(f"{mode} control failed")
    for phase in PHASES:
        direct = {(size, mode, arms["candidate"]["verdict"]) for (boot, _, size, _, _, mode), arms in pairs.items()
                  if boot == phase and arms["candidate"]["route"] == "direct"}
        if not any(mode == "wrong" and status == WA for _, mode, status in direct):
            global_failures.append(f"{phase}: no direct wrong answer")
        for size, summary in summaries.items():
            if (size, "correct", AC) not in direct:
                summary["failures"].append(f"{phase}: no direct correct accept")
    for summary in summaries.values():
        summary["qualified"] = not summary["failures"] and not global_failures
    boots = {}
    for phase in PHASES:
        pairs_on_boot = [arms for key, arms in pairs.items() if key[0] == phase]
        candidates = [arms["candidate"] for arms in pairs_on_boot]
        routes = Counter(r["route"] for r in candidates)
        controls = defaultdict(list)
        for (boot, _, _, _, _, mode), arms in pairs.items():
            if boot == phase and mode != "correct":
                controls[mode].append(arms["candidate"])
        boots[phase] = dict(
            candidate_control_outcomes={mode: outcomes_by_route(samples) for mode, samples in controls.items()},
            public_requests=2 * len(candidates), target_executions=2 * len(candidates) + routes["confirmed"],
            candidate_routes=dict(routes),
            native_control_cpu_ns=sum(arms["native"]["final_cpu_ns"] for arms in pairs_on_boot),
            direct_meter_cpu_ns=sum(r["final_cpu_ns"] for r in candidates if r["route"] == "direct"),
            confirmed_first_meter_cpu_ns=sum(r["first_cpu_ns"] for r in candidates if r["route"] == "confirmed"),
            confirmed_native_cpu_ns=sum(r["final_cpu_ns"] for r in candidates if r["route"] == "confirmed"),
            ordinary_native_cpu_ns=sum(r["final_cpu_ns"] for r in candidates if r["route"] == "native"),
        )
    return dict(boots=boots, global_failures=global_failures, nominees=summaries)


def export_environment(plan, result, operator, public):
    from pilot_panel import environment_for

    env = environment_for(operator, plan, "candidate", public)
    desired = {(sha(plan["inputs"][size]["stdin"].encode()), ms) for size, ms in plan["protocol"]["nominees"].items()
               if result["nominees"][size]["qualified"]}
    registry = json.loads(env[REGISTRY])
    require(registry["schema"] == (2 if public else 1), "incorrect registry schema")
    entries = []
    for case in registry["cases"]:
        if (case["stdin_sha256"], case["time_ms"]) in desired:
            require(case["source_language"] == "CPP20" and case["problem_id"] == plan["protocol"]["problem_id"] and
                    case["model_binding"] == plan["models"]["candidate"]["binding"] and
                    (not public or (case["wall_time_ms"] == plan["protocol"]["nominal_wall_ms"] and
                                    case["memory_mb"] == plan["protocol"]["nominal_memory_mb"])), "incorrect nominal case")
            entries.append(case)
    require(len(entries) == len(desired) and {(e["stdin_sha256"], e["time_ms"]) for e in entries} == desired,
            "missing or repeated qualified case")
    if not public and not entries:
        raise ValueError("no qualified cases for a sealed worker")
    env[REGISTRY] = json.dumps(dict(schema=registry["schema"], cases=entries))
    env[AUTO] = env[CONFIRM] = "on" if public and entries else "off"
    return env


def replay(payload=None):
    plan, reg = registered(payload)
    return plan, qualify(plan, collect(plan, reg))


def main(folder=HERE, study_replay=replay):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload", type=Path)
    actions = cli.add_mutually_exclusive_group()
    for option in ("verify", "controller-env", "worker-env"):
        actions.add_argument("--" + option, action="store_true")
    args = cli.parse_args()
    plan, result = study_replay(args.payload)
    if args.verify or args.controller_env or args.worker_env:
        require(result == read(folder / "results.json"), "published pilot decisions differ from raw replay")
    if args.controller_env or args.worker_env:
        script = HERE.parent / "gce-v13-judge-transfer/verify.py"
        operator = subprocess.check_output([sys.executable, "-B", str(script), "--operator-env"])
        require(sha(operator) == read(folder / "registration.json")["base_files"]["operator.json"],
                "reconstructed worker settings differ from the sealed operator environment")
        result = export_environment(plan, result, json.loads(operator), args.controller_env)
    elif args.verify:
        count = sum(phase["public_requests"] for phase in result.get("whole_panel", result["boots"]).values())
        print(f"Verified {count} paired-arm public requests and both nominal case gates.")
        return
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
