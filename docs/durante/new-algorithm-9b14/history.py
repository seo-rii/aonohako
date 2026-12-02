"""Recalculate the frozen AMD factor and test it on older managed panels."""
import argparse
from collections import defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parent
MODEL = "AMD EPYC 9B14"


def read(path):
    return json.loads(path.read_bytes())


def samples(folder, cases, repetitions, digest, single=False):
    path = folder / "trials.jsonl.gz"
    journal = gzip.decompress(path.read_bytes()) if path.exists() else (folder / "trials.jsonl").read_bytes()
    if sha256(journal).hexdigest() != digest:
        raise ValueError(f"changed native journal in {folder}")
    rows = defaultdict(dict)
    for line in journal.splitlines():
        row = json.loads(line)
        if single and row["mode"] != "single":
            continue
        name, rep = row["case"], row["rep"]
        if (row["returncode"] or name not in cases or rep in rows[name]
                or row["cpu_ns"] != row["user_ns"] + row["system_ns"] or row["cpu_ns"] <= 0
                or any(row[k] != cases[name][k] for k in ("program_sha256", "input_sha256", "stdout_sha256"))):
            raise ValueError(f"changed timing, program or output in {folder}")
        rows[name][rep] = row["cpu_ns"]
    if set(rows) != set(cases) or any(set(v) != set(range(repetitions)) for v in rows.values()):
        raise ValueError(f"incomplete observations in {folder}")
    return rows


def cases(study):
    return {c["case"]: c for c in read(study / "registration.json")["cases"]}


def cloud_samples(directory, panel, repetitions, single=False):
    digest = read(directory / "cloud.json")["journal_sha256"]
    return samples(directory, panel, repetitions, digest, single)


def model_workers(study):
    for folder in sorted((study / "evidence").glob("h[0-9]*")):
        if read(folder / "identity.json")["cpu_model"] == MODEL:
            yield folder


def train():
    previous = STUDIES / "cloud-run-balanced-clock"
    reference = STUDIES / "cloud-run-managed-clock/evidence"
    panel = cases(previous)
    gce = samples(reference / "previous-gce", panel, 7, read(reference / "gce/cloud.json")["balanced_journal_sha256"])
    by_case = defaultdict(list)
    workers = list(model_workers(previous))
    for folder in workers:
        rows = cloud_samples(folder, panel, 7)
        for name, reps in rows.items():
            for start in (0, 3):
                by_case[name].append(Fraction(median(reps[r] for r in range(start, start + 3))))
    if len(panel) != 20 or len(workers) != 3:
        raise ValueError("changed historical calibration cohort")
    ratios = [Fraction(median(gce[k].values())) / median(values) for k, values in by_case.items()]
    return median(ratios), sorted(p.name for p in workers)


def verify(study, reference, panel, held, scale, single=False):
    gce = cloud_samples(reference / "evidence/gce", panel, 7)
    rows = []
    for folder in model_workers(study):
        observation = cloud_samples(folder, panel, 3, single)
        for name, reps in observation.items():
            raw = median(reps.values())
            ref = median(gce[name].values())
            error = scale * raw / ref - 1
            rows.append(dict(slot=folder.name, case=name, cloud_ns=raw, gce_ns=ref,
                             held=name in held, relative_error=float(error), passed=abs(error) <= Fraction(3, 10)))
    return dict(all_cases=len(rows), passed=sum(r["passed"] for r in rows), holdout_cases=sum(r["held"] for r in rows),
                holdout_passed=sum(r["held"] and r["passed"] for r in rows),
                worst=max(rows,key=lambda r:abs(r["relative_error"])), misses=[r for r in rows if not r["passed"]])


def replay(fresh=None):
    scale, workers = train()
    reg = read(HERE / "registration.json")
    if scale != Fraction(*reg["scale"]) or MODEL != reg["cpu_model"]:
        raise ValueError("historical scale differs from registration")
    affinity = STUDIES / "cloud-run-affinity-clock"
    managed = STUDIES / "cloud-run-managed-clock"
    global_probes = STUDIES / "cloud-run-global-probes"
    fleets = STUDIES / "cloud-run-probe-fleets"
    original = cases(global_probes)
    affinity_panel = cases(affinity)
    controls = set(read(global_probes / "registration.json")["control_keys"])
    old_held = set(read(global_probes / "registration.json")["holdout_keys"])
    fresh_held = set(read(fleets / "registration.json")["holdout_keys"])
    scores = {"246": verify(affinity, managed, affinity_panel, set(affinity_panel) - controls, scale, True),
              "247": verify(global_probes, global_probes, original, old_held, scale),
              "249": verify(fleets, fleets, cases(fleets), fresh_held, scale)}
    if fresh is not None:
        scores["260"] = verify(fresh, fleets, cases(fleets), fresh_held, scale)
    return dict(scale=list(scale.as_integer_ratio()), training_workers=workers, cohorts=scores)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--fresh", type=Path, help="also verify the fresh placements archived in PR 260")
    args = cli.parse_args()
    print(json.dumps(replay(args.fresh),sort_keys=True,indent=2))
