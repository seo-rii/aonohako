"""Replay a frozen shadow-memory price against held-out public edit-distance decisions."""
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
SOURCE = HERE.parent / "gce-v13-edit-distance"
paired = runpy.run_path(str(HERE.parent / "gce-v13-paired-reference/replay.py"))
read, require, sha = paired["read"], paired["require"], paired["sha"]
FREEZE = "0cc671ae20f2d018765abb2ec049bfed663ec6f9"
REGISTRATION = "e1df95921b247efd56ede73aced5bdc404dd2cba30f66459ef205fa58f637cac"
TRAIN_FREEZE = "ecc2b106147f097d9f92b11e3c50a6cf16c41a0d"
TRAIN_REG = "2f14e82eec4b2a8d2c96c3ebaac41d4744ab1708ba812ed15687abf210cc8325"
PUBLIC = "edit-memory"
MODELS = ("v13", "work", "memory")


def features(response):
    work = response["work_measurement"]
    instructions, rep = work["instructions"], work["rep_bytes"]
    require(type(instructions) is int and instructions > 0 and type(rep) is int and rep >= 0, "invalid work")
    memory = response.get("memory_kb")
    return instructions + rep, memory if type(memory) is int and memory > 0 else None


def read_samples(study, phase, host, plan, reg, commit, binaries=None):
    directory = study / "evidence"
    require(host["base_archive_sha256"] == reg["base_archive_sha256"], "different base image")
    samples, steal = paired["read_boot"](phase, host, plan, reg, binaries, evidence=directory,
                                         registration_commit=commit)
    groups = {key: iter(rows) for key, rows in samples.items()}
    with tarfile.open(directory / (phase + ".tar.gz")) as archive:
        for row in map(json.loads, archive.extractfile("output/trials.jsonl")):
            stage, _, problem, size, solver, factor = row["cell"]
            reading = next(groups[(problem, size), solver, stage, factor])
            reading["work"], reading["memory_kib"] = features(row["receipt"]["work_measurement_shadow"]["response"])
    return samples, steal


def medians(rows):
    return {k: (median(r[k] for r in rows) if all(r[k] is not None for r in rows) else None)
            for k in ("native_ns", "work", "memory_kib")}


def fit(first, second):
    """Match the ratio of native medians from the two historical calibration groups."""
    a, b = medians(first), medians(second)
    require(a["memory_kib"] is not None and b["memory_kib"] is not None, "missing training memory")
    numerator = b["native_ns"] * a["work"] - a["native_ns"] * b["work"]
    denominator = a["native_ns"] * b["memory_kib"] - b["native_ns"] * a["memory_kib"]
    require(denominator != 0, "training memory price is unidentified")
    price = Fraction(numerator, denominator)
    require(price > 0, "expected a positive registered price")
    return price


def estimates(row, anchor, price):
    basic = Fraction(anchor["native_ns"] * row["work"], anchor["work"])
    memory = None
    if anchor["memory_kib"] is not None and row["memory_kib"] is not None:
        memory = anchor["native_ns"] * (row["work"] + price * row["memory_kib"]) / (
            anchor["work"] + price * anchor["memory_kib"])
    return {"v13": row["estimate_ns"], "work": basic, "memory": memory}


def verdict(readings, limit_ns):
    if None in readings:
        return "unavailable"
    decisions = {v <= limit_ns for v in readings}
    return "mixed" if len(decisions) > 1 else ("AC" if decisions.pop() else "TLE")


def outcome(native, prediction):
    if prediction in ("mixed", "unavailable"):
        return prediction
    if native == "mixed":
        return "issued_on_native_mixed"
    return ("correct_" if native == prediction else "wrong_") + prediction


def spread(rows):
    def bounds(key):
        values = [r[key] for r in rows]
        return None if None in values else [min(values), max(values)]
    return {k: bounds(k) for k in ("work", "memory_kib", "native_ns")}


def full_table_bound(narrow, wide):
    """Bound any nonnegative W, M and constant weighting on the recorded ample runs."""
    if any(r["memory_kib"] is None for r in narrow + wide):
        return None
    ceiling = max(Fraction(1), *(Fraction(max(r[k] for r in narrow), min(r[k] for r in wide))
                                 for k in ("work", "memory_kib")))
    slowest_wide = max(r["native_ns"] for r in wide)
    ratio = Fraction(min(r["native_ns"] for r in narrow), slowest_wide)
    needed = Fraction(2, 3) * ratio
    return dict(native_ratio_lower=str(ratio), score_ratio_upper=str(ceiling), required_for_20pct=str(needed),
                both_within_20_impossible=ceiling < needed)


def evaluate(protocol, samples, price):
    errors, counts, cases, regressions = defaultdict(list), defaultdict(Counter), {}, []
    bounds = {}
    ref, *alternatives = protocol["problems"][PUBLIC]["solvers"]
    for size in protocol["sizes"]:
        key = (PUBLIC, size)
        before = samples[key, ref, "before", "ample"]
        anchor = medians(before)
        group = dict(reference=anchor, before=spread(before), after=spread(samples[key, ref, "after", "ample"]), solvers={})
        for solver in alternatives:
            ample = samples[key, solver, "alternatives", "ample"]
            native = median(r["native_ns"] for r in ample)
            predictions = [estimates(r, anchor, price) for r in ample]
            case = dict(native_median_ns=native, ample_ranges=spread(ample), errors={}, limits={})
            for model in MODELS:
                values = [p[model] for p in predictions]
                err = None if None in values else Fraction(median(values), native) - 1
                case["errors"][model] = str(err) if err is not None else None
                if err is not None:
                    errors[model].append(abs(err))
            for factor in protocol["factors"]:
                rows = samples[key, solver, "alternatives", factor]
                limit = paired["guest"]["deadline"](factor, [r["native_ns"] for r in before], protocol["ample_ms"])
                native_accepts = sum(r["native_ac"] for r in rows)
                truth = {0: "TLE", len(rows): "AC"}.get(native_accepts, "mixed")
                predictions = [estimates(r, anchor, price) for r in rows]
                outcomes = {}
                for model in MODELS:
                    prediction = verdict([v[model] for v in predictions], limit * 1_000_000)
                    outcomes[model] = outcome(truth, prediction)
                    counts[model][outcomes[model]] += 1
                if outcomes["memory"].startswith("wrong_") and outcomes["memory"] != outcomes["work"]:
                    regressions.append([size, solver, factor])
                case["limits"][factor] = dict(limit_ms=limit, native=truth, native_accepts=native_accepts,
                                              outcomes=outcomes)
            group["solvers"][solver] = case
        bounds[str(size)] = full_table_bound(samples[key, "full16", "alternatives", "ample"],
                                            samples[key, "full-table", "alternatives", "ample"])
        cases[str(size)] = group
    stats = {model: dict(median_absolute_error=str(median(errors[model])) if errors[model] else None,
                         within_20=sum(v <= Fraction(1, 5) for v in errors[model]), available=len(errors[model]))
             for model in MODELS}
    pairs = len(alternatives) * len(protocol["sizes"])
    passes = (stats["memory"]["within_20"] == pairs and median(errors["memory"]) < median(errors["work"])
              and not regressions and not any(counts["memory"][k] for k in ("unavailable", "mixed", "issued_on_native_mixed")))
    return dict(groups=cases, errors=stats, counts=counts, new_wrong_cells=regressions, passes=passes,
                posthoc_full16_over_full_table=bounds)


def replay(payload=None):
    source, origin = read(SOURCE / "plan.json"), read(SOURCE / "registration.json")
    reg, plan = read(HERE / "registration.json"), read(HERE / "plan.json")
    base, baseline = paired["registered"]()
    protocol = plan["protocol"]
    require(sha((SOURCE / "registration.json").read_bytes()) == TRAIN_REG and
            sha((SOURCE / "plan.json").read_bytes()) == origin["payload"]["plan.json"], "different training inputs")
    require(sha((HERE / "registration.json").read_bytes()) == REGISTRATION and
            reg["payload"]["plan.json"] == sha((HERE / "plan.json").read_bytes()) and
            reg["expected_rows"] == {".": 184} and protocol == read(HERE / "protocol.json") and
            plan["inputs"] == {PUBLIC: prepare.inputs(protocol)}, "different study registration")
    require(plan["runtime"] == source["runtime"] == baseline["runtime"] and
            plan["controller"] == baseline["controller"] and reg["base_archive_sha256"] == base["archive_sha256"]
            and all(base["payload"][f] == h for f, h in reg["base_files"].items())
            and plan["original_overlay"] == origin["archive_sha256"] and
            all(plan["binaries"][s] == h for s, h in source["binaries"].items()) and
            all(reg["payload"]["bin/" + s] == h for s, h in plan["binaries"].items()) and
            plan["source_sha256"] == sha((HERE / "narrow_table.cpp").read_bytes()), "unexpected study binaries")
    old_host = read(SOURCE / "evidence/infrastructure.json")["primary"]
    old_samples, _ = read_samples(SOURCE, "primary", old_host, source, origin, TRAIN_FREEZE)
    two = old_samples[("edit-distance", 3072), "two-row", "before", "ample"]
    full = old_samples[("edit-distance-calibration", 3072), "full-table", "before", "ample"]
    require(len(two) == len(full) == 5, "missing frozen training controls")
    price = fit(two, full)
    require(str(price) == protocol["price_work_per_kib"], "price differs from preregistration")
    cloud = read(HERE / "evidence/infrastructure.json")
    require(set(cloud) == set(protocol["phases"]) and
            all(len({h[k] for h in [old_host, *cloud.values()]}) == 3
                for k in ("boot_sha256", "instance_id", "boot_disk_id")), "duplicate or missing guest")
    binaries = paired["optional_binaries"](payload, reg, plan) if payload else None
    boots = {}
    for phase in protocol["phases"]:
        samples, steal = read_samples(HERE, phase, cloud[phase], plan, reg, FREEZE, binaries)
        boots[phase] = dict(**evaluate(protocol, samples, price), steal_ticks=steal)
    return dict(price_work_per_kib=str(price), training={"two-row": medians(two), "full-table": medians(full)},
                boots=boots, passes_both=all(b["passes"] for b in boots.values()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--payload", type=Path, help="also reconstruct every held-out HTTP request from its registered ELF")
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == read(HERE / "results.json"), "published results differ")
        print("Verified the historical price, 368 new public requests and 96 held-out deadline cells.")
    else:
        print(json.dumps(result, indent=2))
