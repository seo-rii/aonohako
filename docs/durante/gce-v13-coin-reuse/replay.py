"""Recompute the transferred store price and test it on independently timed public HTTP runs."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import json
from pathlib import Path
import runpy
from statistics import median
import tarfile

import prepare

HERE = Path(__file__).resolve().parent
paired = runpy.run_path(str(HERE.parent / "gce-v13-paired-reference/replay.py"))
read, require, sha = paired["read"], paired["require"], paired["sha"]
FREEZE = "cdcb157f08f5bfc7318c88ba6f8154c2323db124"
REG = "be41878223b7f43b7fb0c099854e1aef3b991dc031ed18a39f40dbe4a00fb690"
PROBE_PLAN = "46bab45b1258a3e8d0ee5b8f00f48bab922783388a20bfa5538c8d268f6be26d"


def fitted_price(native_ratio, coin_work, slow_work, coin_repeats, slow_repeats):
    numerator = native_ratio * coin_work - slow_work
    denominator = slow_repeats - native_ratio * coin_repeats
    if not denominator or numerator / denominator <= 0:
        raise ValueError("no unique positive repeat price")
    return numerator / denominator


def read_probe(phase, host, plan):
    archive = HERE / "evidence" / ("probe-" + phase + ".tar.gz")
    proto = plan["protocol"]
    require(host["registration_commit"] == proto["feature_registration"] and host["archive_sha256"] == prepare.ARCHIVE and
            host["exit"] == 0 and host["raw_sha256"] == sha(archive.read_bytes()), "different standalone study")
    plat, clean = host["platform"], host["cleanup"]
    require(plat["cpu_platform"] == "AMD Milan" and plat["threads_per_core"] == 1 and
            clean["key_removed"] and clean["instance_http"] == clean["boot_disk_http"] == 404, "invalid standalone guest")
    groups = defaultdict(lambda: defaultdict(list))
    with tarfile.open(archive) as t:
        platform = json.load(t.extractfile("output/platform.json"))
        require(platform["cpus"] == [1] and platform["phase"] == phase and platform["plan_sha256"] == PROBE_PLAN and
                host["boot_sha256"] == platform["boot_sha256"], "wrong external plan or CPU")
        rows = list(map(json.loads, t.extractfile("output/trials.jsonl")))
        require(len(rows) == 108, "incomplete external collection")
        for i, row in enumerate(rows):
            inp, solver = row["case"].split("-", 1)
            if inp == "train":
                answer = prepare.base["coin_input"](524309, 3)["expected_stdout"]
            else:
                answer = plan["inputs"][inp]["2097169"]["expected_stdout"]
            require(row["index"] == i and row["exit_code"] == 0 and row["stdout_sha256"] == sha(answer.encode()),
                    "wrong external run or answer")
            g = groups[inp, solver]
            if row["arm"] == "native":
                g["native"].append(row["user_us"] + row["system_us"])
                continue
            require(row["arm"] in {"rep", "joint"}, "unexpected external instrumentation")
            records = list(map(json.loads, t.extractfile(f"output/records-{i:03d}/process-{row['pid']}.jsonl")))
            start, end = records
            require(start["event"] == "start" and start["cpuid_profile"] == "x86-64-v2" and end["event"] == "end" and
                    end["quality"] == "uninterrupted" and end["valid"] and end["app_exit_code"] == 0 and
                    end["threads_complete"] and end["signals_observed"] == 0, "invalid standalone work")
            g[row["arm"]].append(end["instructions"] + end["rep_bytes"])
            if row["arm"] == "joint":
                r = json.load(t.extractfile(f"output/reuse-{i:03d}.json"))
                require(0 <= r["top_repeats"] <= r["repeated_destinations"] <= r["store_visits"], "invalid repeat count")
                g["R"].append(r["repeated_destinations"])
    expected = {(inp, solver) for inp in ["train", *proto["problems"]] for solver in plan["binaries"]}
    require(expected == groups.keys(), "changed set of diagnostic inputs")
    result = {}
    for key, g in groups.items():
        require(len(g["native"]) == 5 and len(g["rep"]) == len(g["joint"]) == len(g["R"]) == 2 and
                len(set(g["R"])) == len(set(g["rep"] + g["joint"])) == 1, "incomplete or unstable feature")
        result[key] = dict(native_us=median(g["native"]), W=g["rep"][0], R=g["R"][0])
    return result


def public_work(phase, samples):
    counters = defaultdict(list)
    with tarfile.open(HERE / "evidence" / (phase + ".tar.gz")) as t:
        for r in map(json.loads, t.extractfile("output/trials.jsonl")):
            stage, _, problem, size, solver, factor = r["cell"]
            work = r["receipt"]["work_measurement_shadow"]["response"]["work_measurement"]
            counters[(problem, size), solver, stage, factor].append(work["instructions"] + work["rep_bytes"])
    for key, values in counters.items():
        for record, work in zip(samples[key], values, strict=True):
            record["W"] = work


def evaluate(plan, samples, features, price):
    proto = plan["protocol"]
    orders, counts, errors, recovered, new_errors = {}, defaultdict(Counter), defaultdict(list), [], []
    for inp, size in paired["guest"]["cases"](plan):
        ref, *solvers = proto["problems"][inp]["solvers"]
        key = inp, size
        initial = samples[key, ref, "before", "ample"]
        base_native = median(r["native_ns"] for r in initial)
        ref_work = median(r["W"] for r in initial)
        ref_score = ref_work + price * features[inp, ref]["R"]
        data = dict(native_reference_ns=base_native, raw_reference_work=ref_work, reference_R=features[inp,ref]["R"], solvers={})
        for solver in solvers:
            reuse = features[inp, solver]["R"]

            def estimates(r):
                return dict(v13=Fraction(r["estimate_ns"]), point=Fraction(base_native * r["W"], ref_work),
                            reuse=base_native * (r["W"] + price * reuse) / ref_score)

            ample = samples[key, solver, "alternatives", "ample"]
            native = median(r["native_ns"] for r in ample)
            estimates_by_model = {m:median(estimates(r)[m] for r in ample) for m in ("v13","point","reuse")}
            ratios = {m:ns/native-1 for m,ns in estimates_by_model.items()}
            for m,err in ratios.items():
                errors[m].append(abs(err))
            entry = dict(native_ample_median_ns=native, estimate_ample_median_ns={m:str(v) for m,v in estimates_by_model.items()},
                         signed_errors={m:str(v) for m,v in ratios.items()}, R=reuse, limits={})
            for f in proto["factors"]:
                trials = samples[key, solver, "alternatives", f]
                limit = paired["guest"]["deadline"](f, [r["native_ns"] for r in initial], proto["ample_ms"]) * 1_000_000
                truth = [r["native_ac"] for r in trials]
                verdicts = {m:[estimates(r)[m] <= limit for r in trials] for m in estimates_by_model}
                outcomes = {m:paired["outcome"](truth,preds) for m,preds in verdicts.items()}
                for m,result in outcomes.items():
                    counts[m][result] += 1
                if len(set(truth)) == 1:
                    if any(p == v and t != v for p,t,v in zip(verdicts["point"], verdicts["reuse"], truth, strict=True)):
                        new_errors.append([inp,solver,f])
                    if outcomes["point"].startswith("false_") and outcomes["reuse"] == "correct":
                        recovered.append([inp,solver,f])
                entry["limits"][f] = dict(deadline_ns=limit, samples=trials, outcomes=outcomes)
            data["solvers"][solver] = entry
        orders[inp] = data
    medians = {m:median(e) for m,e in errors.items()}
    within = {m:sum(e <= Fraction(1,5) for e in err) for m,err in errors.items()}
    return dict(inputs=orders, counts=counts, median_absolute_relative_error={m:str(v) for m,v in medians.items()},
                within_twenty_percent=within, recovered=recovered, new_errors=new_errors,
                passes=medians["reuse"] < medians["point"] and within["reuse"] == 6 and not new_errors)


def replay(overlay=None):
    reg, plan = read(HERE/"registration.json"), read(HERE/"plan.json")
    base_reg, base_plan = paired["registered"]()
    require(sha((HERE/"registration.json").read_bytes()) == REG and reg["payload"]["plan.json"] == sha((HERE/"plan.json").read_bytes())
            and plan["protocol"] == read(HERE/"protocol.json") and reg["expected_rows"] == {".":150} and
            reg["probe_archive_sha256"] == prepare.ARCHIVE and reg["base_archive_sha256"] == base_reg["archive_sha256"] and
            plan["controller"] == base_plan["controller"] and plan["runtime"] == base_plan["runtime"], "changed study registration")
    for k,v in reg["base_files"].items():
        require(base_reg["payload"][k] == v, "different base file")
    for k,v in plan["binaries"].items():
        require(reg["payload"]["bin/"+k] == v, "changed solver")
    require(all(plan["inputs"][n]["2097169"] == prepare.base["coin_input"](2097169, p["base"])
                for n,p in plan["protocol"]["problems"].items()), "changed public oracle or input")
    binaries = paired["optional_binaries"](overlay, reg, plan) if overlay else None
    external, cloud = read(HERE/"evidence/probe-evidence.json"), read(HERE/"evidence/infrastructure.json")
    guests = [*external.values(), *cloud.values()]
    require(set(external) == set(cloud) == {"primary","repeat"} and
            all(len({g[k] for g in guests}) == 4 for k in ("instance_id","boot_disk_id","boot_sha256")), "guests must be independent")
    features = read_probe("primary", external["primary"], plan)
    repeat = read_probe("repeat", external["repeat"], plan)
    require(all(a["R"] == repeat[k]["R"] for k,a in features.items()), "store count differs across external boots")
    first, slow = features["train","coin-first"], features["train","amount-first"]
    price = fitted_price(Fraction(slow["native_us"], first["native_us"]), first["W"], slow["W"], first["R"], slow["R"])
    boots = {}
    for phase,host in cloud.items():
        require(host["base_archive_sha256"] == reg["base_archive_sha256"], "changed public payload")
        samples,steal = paired["read_boot"](phase, host, plan, reg, binaries, evidence=HERE/"evidence", registration_commit=FREEZE)
        public_work(phase, samples)
        boots[phase] = dict(**evaluate(plan, samples, features, price), steal_ticks=steal)
    return dict(price=str(price), training={"coin-first":first,"amount-first":slow}, boots=boots,
                passes_both=all(b["passes"] for b in boots.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--payload", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == read(HERE/"results.json"), "changed price or public verdicts")
        print("Verified 216 external runs, the original training price and 300 public HTTP receipts.")
    else:
        print(json.dumps(result, indent=2))
