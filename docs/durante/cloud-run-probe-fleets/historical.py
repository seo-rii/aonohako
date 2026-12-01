"""Replay #247's fixed probe reference on the first five single-CPU #246 workers."""
import argparse
from collections import defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import subprocess
import sys


def read(path):
    return json.loads(path.read_bytes())


def check(condition, message):
    if not condition:
        raise ValueError(message)


def medians(folder, schedule, cases, mode):
    identity = read(folder / "identity.json")
    cloud = read(folder / "cloud.json")
    source = folder / "trials.jsonl"
    raw = source.read_bytes() if source.is_file() else gzip.decompress(source.with_suffix(".jsonl.gz").read_bytes())
    check(sha256(raw).hexdigest() == cloud["journal_sha256"], "journal SHA-256")
    times = defaultdict(dict)
    for n, (line, expected) in enumerate(zip(raw.splitlines(), schedule, strict=True), 1):
        row = json.loads(line)
        name, rep = expected[:2]
        check([row["case"], row["rep"]] == [name, rep] and row["ordinal"] == n, "trial order")
        if mode == "single":
            check(row["mode"] == expected[2], "affinity trial order")
            if row["mode"] != mode:
                continue
            check(row["launch_affinity"] == [min(identity["affinity"])], "non-pinned trial")
        else:
            check("mode" not in row and identity["affinity"] == [1], "unexpected GCE scheduling")
        case = cases[name]
        check(all(row[k] == case[k] for k in ("program_sha256", "input_sha256", "stdout_sha256")), "artifact/answer")
        check(all(row[k] == v for k, v in identity.items())
              and row["executable_sha256"] == identity["runtime_sha256"][case["language"]], "process identity")
        check(row["returncode"] == 0 and row["cpu_ns"] == row["user_ns"] + row["system_ns"] > 0, "native CPU")
        check(rep not in times[name], "duplicate repetition")
        times[name][rep] = row["cpu_ns"]
    reps = range(3 if mode == "single" else 7)
    check(times.keys() == cases.keys() and all(set(x) == set(reps) for x in times.values()), "incomplete panel")
    return {name: median(group.values()) for name, group in times.items()}


def summary(rows):
    worst = max(rows, key=lambda k: abs(rows[k][2]))
    price, truth, err = rows[worst]
    return dict(total=len(rows), within_30=sum(abs(e) <= Fraction(3, 10) for _, _, e in rows.values()),
                median_absolute_error=float(median(abs(e) for _, _, e in rows.values())),
                worst=dict(case=worst, estimate_ns=price.as_integer_ratio(), reference_ns=truth, signed_error=float(err)))


def historical_inputs(docs, count):
    affinity = docs / "cloud-run-affinity-clock"
    managed = docs / "cloud-run-managed-clock"
    fixed = docs / "cloud-run-global-probes"
    # Each original replay checks immutable registration, schedule, images,
    # deployment identities, every trial and its answer. Recompute the new
    # result below directly from journals, independently of the published prices.
    for study in (affinity, fixed):
        subprocess.run([sys.executable, "-B", str(study / "evaluate.py")], stdout=sys.stderr, check=True)
    a, m, g = [read(folder / "registration.json") for folder in (affinity, managed, fixed)]
    check(a["cases"] == m["cases"] and all(a[k] == m[k] == g[k] for k in ("image", "runtime_bundle_sha256")),
          "different reference image, runtimes or historical programs")
    cases = {r["case"]: r for r in a["cases"]}
    fixed_cases = {r["case"]: r for r in g["cases"]}
    controls = g["control_keys"]
    holdouts = sorted(cases.keys() - set(controls))
    check(len(controls) == len(set(controls)) == 24 and all(cases[k] == fixed_cases[k] for k in controls),
          "controls do not match the frozen input, program and answer")
    check(len(holdouts) == 36 and {cases[k]["problem"] for k in holdouts} == {"bfs", "pairs", "intervals"},
          "unexpected historical targets")
    check(not ({cases[k]["input_sha256"] for k in controls} & {cases[k]["input_sha256"] for k in holdouts}),
          "control input reused for evaluation")
    old_ref = read(managed / "evidence/gce/identity.json")
    new_ref = read(fixed / "evidence/gce/identity.json")
    workers = [read(affinity / "evidence" / f"h{i}" / "identity.json") for i in range(12)]
    check(old_ref["revision"] != new_ref["revision"] and old_ref["cpu_model"] == new_ref["cpu_model"] == "AMD EPYC 7B13",
          "different reference CPU model or reused boot")
    for identity in [old_ref, *workers]:
        check(all(identity[k] == new_ref[k] for k in ("runtime_sha256", "runtime_versions", "accounting", "native_guest_sha256"))
              and identity["guest_sha256"] == new_ref["managed_guest_sha256"], "different launcher, runtimes or accounting")
    forecast = medians(fixed / "evidence/gce", g["orders"]["gce"], fixed_cases, "gce")
    local = []
    scales = []
    for i in range(count):
        phase = f"h{i}"
        samples = medians(affinity / "evidence" / phase, a["orders"][phase], cases, "single")
        scales.append(median(Fraction(forecast[k], samples[k]) for k in controls))
        local.append(samples)
    # Only the same 24 fixed probes contribute to each worker scale.
    truth = medians(managed / "evidence/gce", m["orders"]["gce"], cases, "gce")
    return cases, controls, holdouts, local, scales, truth


def historical(docs):
    cases, controls, holdouts, local, scales, truth = historical_inputs(docs, 5)
    rows = {}
    for key in holdouts:
        price = median(scale * host[key] for scale, host in zip(scales, local))
        rows[key] = price, truth[key], price / truth[key] - 1
    shared = {cases[k]["program_sha256"] for k in controls} & {cases[k]["program_sha256"] for k in holdouts}
    return dict(reference_for_probes="#247 GCE", reference_for_scoring="#245 GCE as registered by #246",
                shared_program_hashes=len(shared), common_control_cases=len(controls),
                selection=[0, 1, 2, 3, 4], mode="single", scales=[s.as_integer_ratio() for s in scales],
                overall=summary(rows), by_runtime={lang: summary({k: v for k, v in rows.items() if cases[k]["language"] == lang})
                                                   for lang in sorted({r["language"] for r in cases.values()})},
                cases={k: dict(estimate_ns=p.as_integer_ratio(), reference_ns=t, relative_error=float(e))
                       for k, (p, t, e) in rows.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    raw = json.dumps(historical(here.parent), indent=2, sort_keys=True) + "\n"
    result = here / "historical-results.json"
    if args.write:
        result.write_text(raw)
    elif result.read_text() != raw:
        raise SystemExit("recorded historical estimates differ")
    print("Verified the fixed-reference rule on all 36 historical held-out cases.")
