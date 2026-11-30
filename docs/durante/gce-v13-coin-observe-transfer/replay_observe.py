"""Verify the ordinary native verdicts, secondary counter reports, and frozen timing errors."""
import argparse
import base64
from collections import Counter
import json
import re
from statistics import median
import sys
import tarfile

from calibration_support import shared_interpolation
from observe_panel import request, schedule
from prepare_observe import HERE, encode, plan_for, read, read_archive, sha, source
from confirm_panel import attempts

FREEZE = "2db5177c7d6ac80f1ed469dcaabcfbd356c87623"
REGISTRATION = "59ac65fd0808b288312a8b308c872dc0588f80e95c82f03b6d238984c2b9a18b"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def registration(payload):
    reg, parent = read("registration.json"), source()
    plan = plan_for(parent)
    candidates = {"bin/"+s: parent["payload"]["bin/"+s] for s in plan["solvers"]}
    files = dict(candidates, controller=parent["payload"]["bin/re-controller"])
    files.update({"plan.json": sha(encode(plan)), "guest.py": sha((HERE/"guest.py").read_bytes()),
                  "observe_panel.py": sha((HERE/"observe_panel.py").read_bytes())})
    require(sha((HERE/"registration.json").read_bytes()) == REGISTRATION and files == reg["payload"] and
            all(reg[k] == parent[k] for k in ("base_files", "base_archive_sha256")) and
            reg["payload"]["controller"] == plan["controller_sha256"], "registration or serving controller")
    cells = plan["protocol"]["cells"]
    require(set(reg["request_sha256"]) == {json.dumps(c,separators=(",",":")) for c in cells}, "registered request set")
    if payload:
        blobs = read_archive(payload, reg)
        for cell in cells:
            artifact = dict(name="Main", mode="exec", data_b64=base64.b64encode(blobs["bin/"+cell[1]]).decode())
            digest = sha(json.dumps(request(plan,cell,artifact)).encode())
            require(digest == reg["request_sha256"][json.dumps(cell,separators=(",",":"))], "serialized ordinary request")
    return plan, reg


def prices(p, report):
    f = p["fitted"]
    cycles = report["latency_bound"]["cycles_x16"] / 16
    shared = f["offset_ns"] + f["cycles"]*cycles + f["bytes"]*report["memory_operand_bytes"]["bytes"]
    op = p["public"]["policy"]
    num = report["instructions"]*op["instruction_ns_numerator"] + report["rep_bytes"]*op["rep_byte_ns_numerator"]
    den = op["ns_denominator"]
    return dict(shared=shared, public_prices=(num+den-1)//den)


def uint64(value):
    return type(value) is int and 0 <= value < 2**64


def check_full_report(p, report):
    unchanged = p["runtime"]["files"]
    install = report["installation"]
    expected = {"launcher_sha256": "dynamorio/bin64/drrun", "client_sha256": "lib/libdurante.so",
                "release_core_sha256": "dynamorio/lib64/release/libdynamorio.so"}
    require(install["source_commit"] == p["runtime"]["upstream"] and install["unchanged_before_after"] is True and
            all(install[k] == unchanged[v] for k,v in expected.items()) and
            install["runtime_source_commit"] == "6847bb210bea0ca11d1bf47704383d6a075da490" and
            install["runtime_patch_sha256"] == "bc899631e407d25e36bccdee29cf9a8451f479ea925a0f5d3d59781f9cf0e159" and
            install["runtime_code_replay_patch_sha256"] == "aad0137aadca8a0932ca22f67ea95260880eb6bb93a229fd540c01241dc80d9d",
            "worker installation")
    require(all(uint64(report[k]) for k in ("schema", "client_version", "processes", "images", "signals_observed")) and
            report["schema"] == report["client_version"] == 1 and report["complete"] is True and
            report.get("reason", "") == "" and not any(k in report for k in
                ("host_glibc_version", "disallowed_cpu_features", "runtime_determinism")) and
            report["quality"] == "uninterrupted" and report["authority"] == "diagnostic_only" and
            report["family"] == "cpp" and report["scope"] == "process_tree_user_code" and
            report["metric"] == "bb_entry_app_instructions" and report["cpuid_profile"] == "x86-64-v2" and
            report["dispatch_profile"] == "default" and report["engine_profile"] == p["runtime"]["engine"] and
            report["processes"] == report["images"] == 1 and report["signals_observed"] == 0 and
            report["integrity_verified"] is False and report["target_libc_attested"] is False,
            "unexpected report scope, identity or diagnostic authority")
    contract = report["measurement_contract"]
    require(uint64(contract["version"]) and contract["trusted_verdict_eligible"] is False and
            contract == dict(version=1, backend="dynamorio", counter_integrity="application_mutable",
                             trusted_verdict_eligible=False, instruction_semantics="basic_block_entry",
                             simd_weighting="one_per_instruction", cpu_time_conversion=None), "diagnostic contract")
    rep = report["rep_breakdown"]
    require(set(rep) == {"version", "movs_entries", "stos_entries", "movs_bytes", "stos_bytes"} and
            all(uint64(x) for x in rep.values()) and
            all(uint64(report[k]) for k in ("rep_entries", "rep_bytes", "unsupported_rep_entries")) and
            all(rep[k+"_bytes"] == 0 or rep[k+"_entries"] > 0 for k in ("movs", "stos")) and
            report["rep_bytes_enabled"] is True and rep["version"] == 1 and report["unsupported_rep_entries"] == 0 and
            report["rep_telemetry_status"] == "movs_stos_only" and
            rep["movs_bytes"]+rep["stos_bytes"] == report["rep_bytes"] and
            rep["movs_entries"]+rep["stos_entries"] == report["rep_entries"], "incomplete REP telemetry")
    latency, operand = report["latency_bound"], report["memory_operand_bytes"]
    require(set(latency) == {"version", "cycles_x16"} and set(operand) == {"version", "bytes"} and
            all(uint64(x) for x in (*latency.values(), *operand.values(), report["instructions"])) and
            latency["version"] == operand["version"] == 1 and 0 < report["instructions"] <= latency["cycles_x16"]//4,
            "missing or incompatible optional counters")


def response_object(pairs):
    fields = dict(pairs)
    require(len(fields) == len(pairs), "duplicate JSON field")
    return fields


def estimate_response(p, response, *, require_shared_interpolation=False):
    """Price an ordinary response using only a completed standalone observation."""
    require(isinstance(response, dict), "expected a single /execute response object")
    require(not any(k.startswith("work_measurement") and k != "work_measurement_observation" for k in response),
            "expected an ordinary native primary verdict")
    obs = response.get("work_measurement_observation")
    require(isinstance(obs, dict), "missing work_measurement_observation")
    require(uint64(obs.get("version")) and obs["version"] == 1 and obs.get("authority") == "diagnostic_only" and
            "steps" not in obs and obs.get("state") == "complete" and obs.get("reason", "") == "",
            "expected a complete diagnostic v1 observation")
    if "stdin_sha256" in obs:
        require(isinstance(obs["stdin_sha256"], str) and re.fullmatch(r"[0-9a-f]{64}", obs["stdin_sha256"]),
                "invalid observed stdin digest")

    # The native controller records which output evidence the measured replay matched.
    source = response.get("verdict_source")
    if response.get("status") == "Time Limit Exceeded":
        require(source in ("cpu_time", "cpu_time_cgroup", "cpu_time_final", "cpu_time_cgroup_final") and
                obs.get("output_check") == "expected_output", "expected a native CPU timeout with verified replay output")
    else:
        require(response.get("status") in ("Accepted", "Wrong Answer") and
                uint64(response.get("exit_code")) and response["exit_code"] == 0 and
                source in ("stdout", "spj", "file_output") and obs.get("output_check") == "native_output",
                "expected matching native and measured output")
    try:
        check_full_report(p, obs["report"])
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"invalid or missing observation report field: {exc}") from exc
    report = obs["report"]
    if require_shared_interpolation:
        cycles_x16 = report["latency_bound"]["cycles_x16"]
        operand_bytes = report["memory_operand_bytes"]["bytes"]
        require(shared_interpolation(cycles_x16, operand_bytes),
                f"outside the shared calibration hull (cycles_x16={cycles_x16}, operand_bytes={operand_bytes})")
    return dict(authority="diagnostic_only", model_reference=p["durante_freeze"], forecast_ns=prices(p, report))


def one(p, row, trace):
    case, _ = row["cell"]
    gold = p["cases"][case]["expected_stdout"]
    r = row["result"]
    require(row["endpoint"] == row["arm"] and r["status"] == "Accepted" and r["exit_code"] == 0 and
            row["stdout"] == gold and r["verdict_source"] == "stdout" and r.get("score") is None and
            0 < r["cpu_time_ns"] <= p["nominal_limits"]["time_ms"] * 1_000_000 and row["elapsed_ns"] > 0 and
            not any(k in r for k in ("work_measurement", "work_measurement_judgment", "work_measurement_execution",
                                     "work_measurement_shadow", "work_measurement_confirmation")), "native primary")
    calls = attempts(trace)
    record = dict(native_primary_ns=r["cpu_time_ns"], elapsed_ns=row["elapsed_ns"])
    obs = r.get("work_measurement_observation")
    if row["arm"] == "native":
        require(calls == ["native"] and obs is None, "native control has a replay")
    else:
        require(obs and obs["version"] == 1 and obs["authority"] == "diagnostic_only", "observation receipt")
        if obs["state"] == "unavailable":
            require(calls in (["native"], ["native", "measured"]) and obs.get("reason") and not obs.get("report"),
                    "invalid unavailable observation")
            record["unavailable"] = obs["reason"]
        else:
            require(obs["state"] == "complete" and obs["output_check"] == "native_output" and
                    calls == ["native", "measured"], "native primary and secondary measured launches")
            report = obs["report"]
            estimate = estimate_response(p, r)
            require(report["memory_operand_bytes"]["bytes"] > 0, "expected memory operands for the registered solver")
            record.update(forecast_ns=estimate["forecast_ns"], instructions=report["instructions"],
                          cycles_x16=report["latency_bound"]["cycles_x16"], bytes=report["memory_operand_bytes"]["bytes"],
                          rep_bytes=report["rep_bytes"])
    return record


PUBLIC_MODELS = ("shared", "public_prices")


def accuracy(cells, models=PUBLIC_MODELS):
    complete = [c for c in cells if c["complete"]]
    result = {}
    for model in models:
        errors = [abs(row["signed_relative_error"][model]) for row in complete
                  if row["signed_relative_error"][model] is not None]
        result[model] = dict(cases=len(complete), within_20_percent=sum(e<=0.2 for e in errors),
                             median_abs_relative_error=median(errors) if errors else None,
                             max_abs_relative_error=max(errors) if errors else None)
    return result


def summarize(p, paired, models=PUBLIC_MODELS):
    cells, elapsed, total = [], Counter(), Counter()
    for case,solver in p["protocol"]["cells"]:
        arms = {arm: [paired[case,solver,rep,arm] for rep in range(p["repetitions"])] for arm in p["arms"]}
        for arm, rows in arms.items():
            elapsed[arm] += sum(r["elapsed_ns"] for r in rows)
            total[arm] += len(rows)
        controls = [r["native_primary_ns"] for r in arms["native"]]
        obs = arms["observe"]
        inside = [r["native_primary_ns"] for r in obs]
        missing = [r["unavailable"] for r in obs if "unavailable" in r]
        c = dict(case=case, solver=solver, independent_native_ns=controls, observation_primary_ns=inside,
                 complete=not missing, unavailable_reasons=missing, observation_samples=obs,
                 independent_median_ns=median(controls), observation_primary_median_ns=median(inside))
        if not missing:
            estimates = {m:[r["forecast_ns"][m] for r in obs] for m in models}
            c["forecast_ns"] = {m:median(values) if None not in values else None for m,values in estimates.items()}
            for key, reference in (("signed_relative_error", c["independent_median_ns"]),
                                   ("relative_to_observation_primary", c["observation_primary_median_ns"])):
                c[key] = {m:ns/reference-1 if ns is not None else None for m,ns in c["forecast_ns"].items()}
        cells.append(c)
    return dict(cells=cells, request_counts=dict(total), caller_elapsed_ns=dict(elapsed),
                caller_ratio=elapsed["observe"]/elapsed["native"], complete_cells=sum(c["complete"] for c in cells),
                observation_samples=sum("forecast_ns" in r for c in cells for r in c["observation_samples"]),
                overall=accuracy(cells, models), by_solver={s:accuracy([c for c in cells if c["solver"]==s], models) for s in p["solvers"]})


def registered_boots(p, reg, evidence, freeze):
    hosts = json.loads((evidence/"infrastructure.json").read_bytes())
    seen = {key: set() for key in ("instance_id","boot_disk_id","boot_sha256")}
    for phase in ("primary","repeat"):
        host = hosts[phase]
        archive = evidence/(phase+".tar.gz")
        platform, cleanup = host["platform"],host["cleanup"]
        for key, records in seen.items():
            require(host[key] and host[key] not in records, "same cloud resource or boot")
            records.add(host[key])
        require(host["exit"] == 0 and host["registration_commit"] == freeze and host["archive_sha256"] == reg["archive_sha256"]
                and host["base_archive_sha256"] == reg["base_archive_sha256"] and sha(archive.read_bytes()) == host["raw_sha256"]
                and platform["threads_per_core"] == 1 and platform["cpu_platform"] == "AMD Milan" and not platform["external_ip"]
                and not platform["service_account"] and platform["disk_auto_delete"] and platform["machine_type"] == "n2d-standard-4"
                and cleanup["instance_http"] == cleanup["boot_disk_http"] == 404 and cleanup["key_removed"], "cloud receipt")
        with tarfile.open(archive) as src:
            guest=json.load(src.extractfile("output/platform.json"))
            rows=list(map(json.loads,src.extractfile("output/trials.jsonl")))
            traces=list(map(json.loads,src.extractfile("output/exec-trace.txt")))
        require(guest["phase"]==phase and guest["boot_sha256"]==host["boot_sha256"] and guest["cpuset"]==guest["siblings"]=="1"
                and guest["affinity"]==[1] and guest["files"]==p["runtime"]["files"] and
                guest["controller_sha256"]==p["controller_sha256"] and guest["plan_sha256"]==reg["payload"]["plan.json"],
                "loaded runtime or CPU placement")
        require(len(rows) == reg["expected_rows"]["."] == len(p["protocol"]["cells"])*len(p["arms"])*p["repetitions"],
                "public request count")
        paired={}
        for i, (row,(idx,events),(rep,cell,arm)) in enumerate(zip(rows,traces,schedule(p,phase),strict=True)):
            require(i==idx==row["index"] and row["arm"]==arm and row["rep"]==rep and row["cell"]==cell and
                    row["request_sha256"]==reg["request_sha256"][json.dumps(cell,separators=(",",":"))], "request identity or order")
            key=(*cell,rep,arm)
            require(key not in paired, "repeated request tuple")
            paired[key]=one(p,row,events)
        yield phase, paired, rows


def replay(payload=None):
    p, reg = registration(payload)
    result = {phase: summarize(p, paired) for phase, paired, _ in registered_boots(p, reg, HERE/"evidence", FREEZE)}
    return dict(boots=result,requests=144,all_cells_complete=all(b["complete_cells"]==12 for b in result.values()))


def standalone_comparison(result, path):
    raw = path.read_bytes()
    require(sha(raw) == "6a43bd69b147ea824f29e86f01c7dfc98f86969c702f1160bfae1ebc6d6f7188",
            "unknown standalone coin transfer results")
    standalone = json.loads(raw)
    comparison = {}
    for boot, public in result["boots"].items():
        prior = {(c["case"], c["solver"]): c for c in standalone[boot]["cells"]}
        require(set(prior) == {(c["case"], c["solver"]) for c in public["cells"]}, "different cross-study cells")
        forecast, cpu = [], []
        for cell in public["cells"]:
            require(cell["complete"], "incomplete public observation for cross-study comparison")
            previous = prior[cell["case"], cell["solver"]]
            forecast.append(cell["forecast_ns"]["shared"] / previous["forecast_ns"]["shared"])
            cpu.append(cell["independent_median_ns"] / previous["median_native_ns"])
        comparison[boot] = dict(shared_forecast_ratio=[min(forecast), max(forecast)],
                                native_reference_ratio=[min(cpu), max(cpu)])
    return comparison


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=lambda p: HERE.joinpath(p).resolve())
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--verify",action="store_true")
    output.add_argument("--standalone-results",type=lambda p: HERE.joinpath(p).resolve())
    output.add_argument("--estimate-response", type=argparse.FileType("rb"), metavar="FILE",
                        help="estimate from one ordinary /execute response (use - for stdin)")
    parser.add_argument("--require-shared-interpolation", action="store_true",
                        help="require an estimate-response counter pair inside the frozen 34-cell calibration hull")
    args=parser.parse_args()
    if args.require_shared_interpolation and args.estimate_response is None:
        parser.error("--require-shared-interpolation requires --estimate-response")
    if args.estimate_response is not None:
        plan, _ = registration(args.payload)
        try:
            response = json.load(args.estimate_response, object_pairs_hook=response_object)
            estimate = estimate_response(plan, response, require_shared_interpolation=args.require_shared_interpolation)
        except ValueError as exc:
            parser.exit(2, f"cannot estimate response: {exc}\n")
        sys.stdout.buffer.write(encode(estimate))
        sys.exit(0)
    result=replay(args.payload)
    if args.verify:
        require(result==read("results.json"),"published scoring differs")
        print("Verified 144 ordinary HTTP requests; complete coverage:", result["all_cells_complete"])
    elif args.standalone_results:
        sys.stdout.buffer.write(encode(standalone_comparison(result, args.standalone_results)))
    else:
        sys.stdout.buffer.write(encode(result))
