"""Replay the frozen v2 price and a target-only minor-fault credit on identical receipts."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median


V1 = Fraction(226406048977406677027924363695616000, 237182194276498343776826736987987937)
POST = Fraction(39, 40)
PAGE_PRICE = Fraction(13_852_773, 9_344)
RADIUS = Fraction(3, 10)
# Decompressed, previously published HTTP journals. Repeats use only their
# first three observations on each process, as in the frozen 119-case panel.
JOURNALS = {
    "product": (
        "component-live-clock/evidence/cloud",
        "c7ab9adbb5740a9950f4ff2947014ebdb37626e36d38d8a138389835283617e9",
    ),
    "repeat-a": (
        "component-repeat-live/evidence/a",
        "d53edab854d663ba01efd8e41ac1c2c2d458a5278624a6ecd80892f613fc0be1",
    ),
    "repeat-b": (
        "component-repeat-live/evidence/b",
        "77e29d9637292a8c508aed308444ebaf89dafbc248a82d4faa1256c48cc607f3",
    ),
    "fresh": (
        "component-target-baseline/evidence",
        "982d8fc5c303c926d7dd1e1b1b7191745309184bf8b8e3bd417ea73eb36b57b4",
    ),
    "heap": (
        "component-heap-holdout/evidence/cloud",
        "0c51e143aa6722c72e0760b5433bd73cd51e47ffdec1f2fdc004d5cb198ef0b5",
    ),
    "native": (
        "component-native-holdout/evidence/cloud",
        "c739b1903d76f00a10eb66d08c389c58a8859007866fd64fcfabcafce180c55d",
    ),
    "price-repeat": (
        "component-price-repeat/evidence",
        "adf434f8ef750c0c050beeef092bec9e00f23cfbd18d8efe1b85e9764b828991",
    ),
    "cutoff": (
        "component-target-cutoff/evidence",
        "33171da3e4a2a1b767dd466d32593038dcad450323465e4d2aebe0d78c95c8ed",
    ),
    "sort": (
        "component-sort-holdout/evidence/cloud",
        "bfa7beb390908e96a8640a80b87ae8e0c9248521567828a6b015f0b73d59e52d",
    ),
    "named": (
        "component-named-native/evidence/cloud",
        "e2b05d5d47d2acbcc56e5c309022d36c556e6abf332b6e82b0d7940be9be5bab",
    ),
}


def read(path):
    return json.loads(path.read_bytes())


def truth_and_baselines(studies):
    """Original estimates on these receipts serve as independent reconstruction checks."""

    def cases(study):
        return read(studies / study / "results.json")["cases"]

    recorded = {}
    baseline = read(studies / "component-target-baseline/results.json")
    for name, source in (
        ("product", "cloud-product-final"),
        ("repeat-a", "cloud-repeat-a"),
        ("repeat-b", "cloud-repeat-b"),
        ("fresh", None),
    ):
        group = baseline["archived"][source] if source else baseline["fresh"]
        for case, row in group["target_scaled"]["cases"].items():
            recorded[name, case] = row["gce_ns"], Fraction(*row["estimate_ns"]) * POST
    for name, study, ref, key, post in (
        ("heap", "component-heap-holdout", "reference_ns", "estimated_ns", POST),
        ("native", "component-native-holdout", "gce_ns", "estimate_ns", POST),
        ("sort", "component-sort-holdout", "reference_ns", "estimated_ns", 1),
    ):
        for case, row in cases(study).items():
            recorded[name, case] = row[ref], Fraction(*row[key]) * post
    for case, row in cases("component-price-repeat").items():
        recorded["price-repeat", case] = row["gce_ns"], Fraction(*row["adjusted"]["ns"])
    cutoff = studies / "component-target-cutoff/evidence"
    protocol = read(cutoff / "protocol.json")
    (completed,) = [row for row in read(cutoff / "decisions.json") if row["reference_cpu_ns"] is not None]
    recorded["cutoff", protocol["case"]] = (
        protocol["spec"]["gce_median_ns"],
        Fraction(*completed["reference_cpu_ns"]) * POST,
    )
    named = studies / "component-named-native"
    pinned = read(named / "evidence/gce/audit.json")["medians"]
    for row in read(named / "evidence/cloud/block-decisions.json"):
        recorded["named", row["case"]] = pinned[row["case"]]["cpu_ns"], Fraction(*row["reference_cpu_ns"])
    if len(recorded) != 119:
        raise ValueError("expected 119 completed comparisons")
    return recorded


def calibration(payload, reference):
    totals, pairs = payload["probes"], payload["component_probes"]
    if set(reference) != set(totals) or set(reference) != set(pairs) or len(reference) != 24:
        raise ValueError("incomplete standard boot profile")
    rates = []
    for part in ("user_ns", "system_ns"):
        ratios = []
        for name, ref in reference.items():
            reps = pairs[name]
            if len(reps) != 3 or [r["user_ns"] + r["system_ns"] for r in reps] != totals[name]:
                raise ValueError("inconsistent control measurements")
            m = median(r[part] for r in reps)
            if m:
                ratios.append(Fraction(ref[part], m))
        if len(ratios) < 13:
            raise ValueError("unbounded median calibration")
        rates.append(median(sorted(ratios)[11:13]))
    return tuple(rates)


def launches(folder, expected_hash, label, reference):
    raw = gzip.decompress((folder / "http.jsonl.gz").read_bytes())
    if sha256(raw).hexdigest() != expected_hash:
        raise ValueError(f"changed evidence for {label}")
    workers = read(folder / "enrollment.json")
    nonces = [w["instance"] for w in workers]
    if len(set(nonces)) != 5:
        raise ValueError("five distinct processes required")
    rates, runs = {}, defaultdict(lambda: defaultdict(list))
    for line in raw.splitlines():
        r = json.loads(line)
        slot, path = r["slot"], r["path"]
        if path not in ("/internal/clock-probes", "/execute"):
            continue
        if r["expected_instance"] != nonces[slot] or r["response_instance"] != nonces[slot]:
            raise ValueError("process identity mismatch")
        if path == "/internal/clock-probes":
            payload = r["body"] if "body" in r else json.loads(r["response_body"])
            current = calibration(payload, reference)
            if rates.setdefault(slot, current) != current:
                raise ValueError("cached calibration changed")
            continue
        if label == "product" and r["scenario"] != "sdk/" + r.get("case", ""):
            continue
        if label == "cutoff" and r["phase"] != "B":
            continue
        if r.get("block") not in (None, 0):
            continue
        case = "jvm-contest-kmp" if label == "cutoff" else r.get("case", r.get("phase"))
        terminal = r["terminal"]
        if (terminal["status"], terminal["exit_code"], terminal["verdict_source"]) != (
            "Accepted",
            0,
            "stdout",
        ):
            raise ValueError(f"incomplete launch in {label}/{case}")
        a = terminal["cpu_accounting"]
        if a["selected_source"] != "wait_rusage" or a["wait_target_ns"] != terminal["cpu_time_ns"]:
            raise ValueError("wrong CPU source or total")
        runs[case][slot].append(a)
    return rates, runs


def launch_prices(a, rates, counts):
    """Price one native receipt twice, charging the same per-page price."""
    fields = (
        "wait_user_ns",
        "wait_system_ns",
        "rusage_baseline_user_ns",
        "rusage_baseline_system_ns",
        "rusage_baseline_ns",
        "wait_target_ns",
        "minor_faults_baseline",
        "wait_minor_faults",
        "wait_target_minor_faults",
        "wait_max_rss_kb",
    )
    if any(type(a.get(k)) is not int or a[k] < 0 for k in fields):
        raise ValueError("incomplete or negative target CPU or page accounting")
    user = a["wait_user_ns"] - a["rusage_baseline_user_ns"]
    system = a["wait_system_ns"] - a["rusage_baseline_system_ns"]
    total, baseline, target = (
        a[k] for k in ("wait_minor_faults", "minor_faults_baseline", "wait_target_minor_faults")
    )
    if (
        min(user, system, total, baseline, target) < 0
        or user + system != a["wait_target_ns"]
        or total - baseline != target
    ):
        raise ValueError("invalid target CPU or target fault delta")
    if a["rusage_baseline_user_ns"] + a["rusage_baseline_system_ns"] != a["rusage_baseline_ns"]:
        raise ValueError("inconsistent helper CPU baseline")
    counts["receipts"] += 1
    rss_pages = Fraction(a["wait_max_rss_kb"], 4)
    user_price, system_price = user * rates[0], system * rates[1]
    result = []
    for name, faults in (("v2", total), ("target_faults", target)):
        credit = min(faults, rss_pages) * PAGE_PRICE
        counts[name + "_rss_strictly_caps"] += faults > rss_pages
        counts[name + "_system_strictly_caps"] += credit > system_price
        counts[name + "_zero_remaining_system"] += credit >= system_price
        result.append(user_price + system_price - min(system_price, credit))
    counts["aligned_price_increased"] += result[1] > result[0]
    if result[1] < result[0]:
        raise ValueError("target fault reduction decreased the estimated price")
    return result, baseline


def ratio_row(value, reference):
    signed = value / reference - 1
    return {
        "ns": value.as_integer_ratio(),
        "signed_error": signed.as_integer_ratio(),
        "signed_error_pct": float(100 * signed),
        "within_30": abs(signed) <= RADIUS,
    }


def summarize(rows, key):
    errors = {name: Fraction(*r[key]["signed_error"]) for name, r in rows.items()}
    worst = max(errors, key=lambda k: abs(errors[k]))
    return {
        "within_30": sum(abs(e) <= RADIUS for e in errors.values()),
        "median_absolute_error_pct": float(100 * median(abs(e) for e in errors.values())),
        "worst": worst,
        "worst_signed_error_pct": float(100 * errors[worst]),
        "misses": {k: float(100 * e) for k, e in errors.items() if abs(e) > RADIUS},
    }


def offset_sensitivity(rows, model):
    """Intersect the additive-offset intervals from all observed comparisons."""
    lower = []
    upper = []
    for name, row in rows.items():
        value = Fraction(*row[model]["ns"])
        lower.append(((1 - RADIUS) * row["gce_ns"] - value, name))
        upper.append(((1 + RADIUS) * row["gce_ns"] - value, name))
    low, low_case = max(lower)
    high, high_case = min(upper)
    return {
        "feasible": low <= high,
        "lower_ns": low.as_integer_ratio(),
        "lower_case": low_case,
        "upper_ns": high.as_integer_ratio(),
        "upper_case": high_case,
    }


def analyze(studies):
    original = truth_and_baselines(studies)
    reference_file = studies / "component-live-clock/evidence/cloud/component_reference.json"
    if (
        sha256(reference_file.read_bytes()).hexdigest()
        != "04f032c5bfc667b4a39354afc127634d036326e9aafa0e90167eaadcc793b218"
    ):
        raise ValueError("changed common 24-control reference")
    reference = read(reference_file)["medians"]
    rows = {}
    all_caps = Counter()
    caps_by_language = defaultdict(Counter)
    baselines = []
    for group, (path, digest) in JOURNALS.items():
        folder = studies / path
        rates, measurements = launches(folder, digest, group, reference)
        for case, slots in measurements.items():
            if set(slots) != set(range(5)) or any(len(x) != 3 for x in slots.values()):
                raise ValueError(f"expected 5×3 launches for {group}/{case}")
            counts, page_baselines = Counter(), []
            worker_medians = [[], []]
            for slot, samples in slots.items():
                values = [[], []]
                for a in samples:
                    pair, baseline = launch_prices(a, rates[slot], counts)
                    for bucket, estimate in zip(values, pair):
                        bucket.append(estimate)
                    page_baselines.append(baseline)
                for bucket, v in zip(worker_medians, values):
                    bucket.append(median(v))
            v2, aligned = (V1 * POST * sorted(x)[1] for x in worker_medians)
            ref, expected = original[group, case]
            if v2 != expected:
                raise ValueError(f"published and replayed v2 differ for {group}/{case}")
            baselines.extend(page_baselines)
            all_caps.update(counts)
            caps_by_language[case.partition("-")[0]].update(counts)
            rows[f"{group}/{case}"] = {
                "gce_ns": ref,
                "v2": ratio_row(v2, ref),
                "target_faults": ratio_row(aligned, ref),
                "baseline_minor_faults_min_median_max": [
                    min(page_baselines),
                    median(page_baselines),
                    max(page_baselines),
                ],
                "credit_counts": dict(counts),
            }
    if set(rows) != {f"{group}/{case}" for group, case in original} or all_caps["receipts"] != 119 * 15:
        raise ValueError("missing observations")
    return {
        "comparison_count": len(rows),
        "changed_estimates": sum(r["v2"]["ns"] != r["target_faults"]["ns"] for r in rows.values()),
        "prices": {"v2_factor": (V1 * POST).as_integer_ratio(), "page_ns": PAGE_PRICE.as_integer_ratio()},
        "v2": summarize(rows, "v2"),
        "target_faults": summarize(rows, "target_faults"),
        "baseline_minor_faults_min_median_max": [min(baselines), median(baselines), max(baselines)],
        "credit_counts": dict(all_caps),
        "credit_counts_by_language": dict(caps_by_language),
        "retrospective_offset_sensitivity": {
            model: offset_sensitivity(rows, model) for model in ("v2", "target_faults")
        },
        "cases": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--studies",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="directory containing the published studies (default: sibling directories)",
    )
    print(json.dumps(analyze(parser.parse_args().studies), indent=2, sort_keys=True, allow_nan=False))
