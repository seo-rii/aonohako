"""Replay the registered transfer checks against the pinned Milan CPU."""
import argparse
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
from statistics import median
import subprocess
import sys

from score import HERE, compare, journal, read_json, score

PREVIOUS = HERE.parent / "cloud-run-balanced-clock"
ACCOUNTING = "linux_wait4_child_user_plus_system_us"


def historical_times(root):
    # The older study also has a module named score. Run its original verifier
    # with its own import path before consuming the frozen Cloud Run journals.
    subprocess.run([sys.executable, "-B", str(PREVIOUS / "evaluate.py")], check=True,
                   stdout=subprocess.DEVNULL)
    registration = read_json(PREVIOUS / "registration.json")
    cases = {r["case"]: r for r in registration["cases"]}
    models = registration["required_cpu_models"]
    source = root / "previous-gce"
    identity = read_json(source / "identity.json")
    gce = read_json(root / "gce" / "identity.json")
    platform = read_json(root / "gce" / "cloud.json")
    raw = journal(source)
    rows = list(map(json.loads, raw.splitlines()))
    if (len(cases) != 20 or len(rows) != 140 or platform["balanced_rows"] != len(rows)
            or platform["balanced_journal_sha256"] != sha256(raw).hexdigest()
            or identity["panel_sha256"] != registration["panel_sha256"]
            or any(identity[k] != gce[k] for k in ("service", "revision", "cpu_model", "kernel"))
            or identity["accounting"] != ACCOUNTING):
        raise ValueError("previous panel differs from the reference collection")
    groups = {model: [] for model in models}
    hosts = {}
    runtime_by_case = {}
    for directory in sorted((PREVIOUS / "evidence").glob("h[0-9]*")):
        archived = read_json(directory / "identity.json")
        if (any(archived[k] != identity[k] for k in ("runtime_sha256", "guest_sha256", "panel_sha256", "accounting"))
                or archived["instance_uuid"] == identity["instance_uuid"]):
            raise ValueError("previous Cloud Run and GCE guests or runtimes differ")
        samples = defaultdict(dict)
        for row in map(json.loads, journal(directory).splitlines()):
            name = row["case"]
            if runtime_by_case.setdefault(name, row["executable_sha256"]) != row["executable_sha256"]:
                raise ValueError(f"previous executable changed for {name}")
            samples[name][row["rep"]] = row["cpu_ns"]
        if archived["cpu_model"] in groups:
            groups[archived["cpu_model"]].append(directory.name)
            hosts[directory.name] = samples
    by_case = defaultdict(list)
    order = [(key, rep) for rep in range(7) for key in sorted(cases, key=lambda key:
             sha256(f"common-cpu-v1/gce/{rep}/{key}".encode()).digest())]
    for ordinal, ((key, rep), row) in enumerate(zip(order, rows), 1):
        c = cases[key]
        if ((row["case"], row["rep"], row["ordinal"]) != (key, rep, ordinal)
                or any(row[k] != v for k, v in identity.items())
                or any(row[k] != c[k] for k in ("program_sha256", "input_sha256", "stdout_sha256"))
                or row["executable_sha256"] != runtime_by_case[key] or row["returncode"] != 0
                or any(type(row[k]) is not int or row[k] < 0 for k in ("system_ns", "user_ns", "cpu_ns"))
                or row["user_ns"] + row["system_ns"] != row["cpu_ns"] or not row["cpu_ns"] or row["elapsed_ns"] <= 0):
            raise ValueError(f"invalid previous GCE execution {ordinal}")
        by_case[key].append(row["cpu_ns"])
    refs = {name: median(ns) for name, ns in by_case.items()}
    langs = {name: c["language"] for name, c in cases.items()}
    estimates = []
    case_prices = defaultdict(list)
    starts = []
    for fleet in product(*(groups[model] for model in models)):
        for start in (0, 3):
            prices = {}
            for name in cases:
                ns = median(median(hosts[h][name][r] for r in range(start, start + 3)) for h in fleet)
                prices[name] = ns
                case_prices[name].append(Fraction(ns))
            estimates.append((fleet, prices))
            starts.extend([start] * len(prices))
    report = compare(refs, estimates, langs)
    for row, start in zip(report["comparisons"], starts):
        row["first_repetition"] = start
    ratios = {name: Fraction(refs[name]) / median(case_prices[name]) for name in cases}
    return report, ratios


def exploratory_fleets(hosts, references, languages, scale):
    """Evaluate every three observed placements, keeping summaries and per-case spans."""
    fleets = list(combinations(sorted(hosts), 3))
    results = {}
    for label, multiplier in (("raw", 1), ("common_scale", scale)):
        estimates = [(fleet, {name: median(hosts[h][name] for h in fleet) * multiplier for name in references})
                     for fleet in fleets]
        report = compare(references, estimates, languages)
        errors = defaultdict(list)
        for row in report.pop("comparisons"):
            errors[row["case"]].append(row["relative_error"])
        report["signed_error_range_by_case"] = {name: [min(xs), max(xs)] for name, xs in errors.items()}
        report["passed"] = bool(fleets) and report["overall"]["total"] == report["overall"]["within_30"]
        results[label] = report
    return dict(fleets=len(fleets), placements=len(hosts), **results)


def transfer(root=HERE / "evidence"):
    primary = score(root)
    historical, ratios = historical_times(root)
    scale = median(ratios.values())
    registered = read_json(HERE / "registration.json")
    languages = {c["case"]: c["language"] for c in registered["cases"]}
    reference = primary["reference_median_ns"]
    prices = defaultdict(dict)
    for row in primary["balanced"]["comparisons"]:
        prices[tuple(row["fleet"])][row["case"]] = row["cpu_ns"] * scale
    scaled = compare(reference, prices.items(), languages)
    matched_hosts = sorted(h for h, model in primary["placements"].items() if model == primary["reference_cpu"])
    matched = defaultdict(dict)
    single_hosts = defaultdict(dict)
    for row in primary["single"]["comparisons"]:
        host, = row["fleet"]
        single_hosts[host][row["case"]] = row["cpu_ns"]
        if host in matched_hosts:
            matched[(host,)][row["case"]] = row["cpu_ns"]
    raw_match = compare(reference, matched.items(), languages)
    scaled_match = compare(reference, [(fleet, {k: v * scale for k, v in times.items()})
                                       for fleet, times in matched.items()], languages)
    for analysis in (historical, scaled, raw_match, scaled_match):
        counts = analysis["overall"]
        analysis["passed"] = bool(counts["total"]) and counts["total"] == counts["within_30"]
    return dict(previous_vs_gce=historical, training_cases=len(ratios), per_case_ratios=ratios,
                common_scale=scale, common_scale_exact=[scale.numerator, scale.denominator],
                scaled_vs_gce=scaled, matching_hosts=matched_hosts, matching_cpu=primary["reference_cpu"],
                exact_cpu_vs_gce=raw_match, exploratory_scaled_exact_cpu=scaled_match,
                exploratory_any_three=exploratory_fleets(single_hosts, reference, languages, scale))


def decimal(value):
    if isinstance(value, Fraction):
        return float(value)
    raise TypeError(f"cannot encode {type(value).__name__}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, default=HERE / "evidence")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    data = json.dumps(transfer(args.evidence), sort_keys=True, indent=2, default=decimal) + "\n"
    path = HERE / "transfer-results.json"
    if args.write:
        path.write_text(data)
    elif path.read_text() != data:
        raise SystemExit("transfer results differ")
    print("Verified prior-panel transfer and exact CPU-model comparisons.")
