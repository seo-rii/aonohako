"""Compare completed native CPU/work prices across disjoint public v13 submissions."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile


HERE = Path(__file__).resolve().parent
SOURCES = ("paired-reference", "coin-reference", "coin-interval", "coin-midpoints", "coin-reuse")
MODELS = ("edit", "reference_only", "other_implementations")
TRUSTED = {"maxsub-floor": "kadane", "path-mwis": "roll", "minimum-coins": "coin-first"}


def read(path):
    return json.loads(path.read_bytes())


def require(condition, message):
    if not condition:
        raise ValueError(message)


@dataclass(frozen=True)
class Row:
    study: str
    phase: str
    boot: str
    index: int
    family: str
    input_name: str
    size: int
    stdin_hash: str
    solver: str
    elf: str
    ample: bool
    limit_ms: int
    cpu_ns: int
    work: int
    verdict: str

    def location(self):
        return f"{self.study}/{self.phase}/{self.index}"


def native_verdict(receipt, limit_ms):
    require(receipt.get("cpu_time_normalization") is None and receipt.get("cpu_time_sampling") is None,
            "normalized or sampled native CPU")
    cpu = receipt["cpu_time_ns"]
    require(type(cpu) is int and cpu > 0, "missing native CPU")
    if receipt["status"] == "Accepted":
        require(receipt["verdict_source"] == "stdout" and cpu <= limit_ms * 1_000_000,
                "incorrect native acceptance")
        return "AC"
    require(receipt["status"] == "Time Limit Exceeded" and cpu > limit_ms * 1_000_000 and
            receipt["verdict_source"] in {"cpu_time", "cpu_time_final", "cpu_time_cgroup", "cpu_time_cgroup_final"},
            "unexpected native timeout")
    return "TLE"


def load():
    rows = []
    boots = set()
    manifests = {}
    runtime = None
    for study in SOURCES:
        folder = HERE.parent / ("gce-v13-" + study)
        # These verifiers check the native verdict, stdout, immutable runtime,
        # request order, exact deadlines and execution trace of each guest.
        subprocess.run([sys.executable, "-B", "replay.py", "--verify"], cwd=folder,
                       stdout=subprocess.DEVNULL, check=True)
        plan = read(folder / "plan.json")
        signature = (plan["controller"], plan["runtime"])
        require(runtime is None or runtime == signature, "different controller or runtime")
        runtime = signature
        hosts = read(folder / "evidence/infrastructure.json")
        for phase in ("primary", "repeat"):
            host = hosts[phase]
            boot = host["boot_sha256"]
            require(boot not in boots, "reused guest identity")
            boots.add(boot)
            file = folder / "evidence" / (phase + ".tar.gz")
            digest = hashlib.sha256(file.read_bytes()).hexdigest()
            require(digest == host["raw_sha256"], "source archive changed")
            manifests[f"{study}/{phase}"] = digest
            with tarfile.open(file) as archive:
                for sample in map(json.loads, archive.extractfile("output/trials.jsonl")):
                    _, _, name, size, solver, factor = sample["cell"]
                    data = plan["inputs"][name][str(size)]
                    outer = sample["receipt"]
                    shadow = outer["work_measurement_shadow"]["response"]
                    work = shadow["work_measurement"]
                    rep = work["rep_breakdown"]
                    end = shadow["work_measurement_execution"]
                    require(end["state"] == "complete" and end["output_matches"] and
                            work["complete"] and work["quality"] == "uninterrupted" and
                            work["rep_bytes"] == rep["movs_bytes"] + rep["stos_bytes"],
                            "incomplete or incomparable shadow")
                    limit = sample["limit_ms"]
                    verdict = native_verdict(outer, limit)
                    if verdict == "AC":
                        require(sample["stdout"] == data["expected_stdout"], "incorrect native output")
                    if factor == "ample":
                        require(verdict == "AC", "censored ample training row")
                    family = name if study == "paired-reference" else "minimum-coins"
                    rows.append(Row(study, phase, boot, sample["index"], family, name, size,
                                    hashlib.sha256(data["stdin"].encode()).hexdigest(), solver,
                                    plan["binaries"][solver], factor == "ample", limit, outer["cpu_time_ns"],
                                    work["instructions"] + work["rep_bytes"], verdict))
    return rows, manifests


def interval(rows):
    require(bool(rows), "missing calibration data")
    by_price = sorted(rows, key=lambda r: Fraction(r.cpu_ns, r.work))
    endpoints = [by_price[0], by_price[-1]]
    return tuple(Fraction(r.cpu_ns, r.work) for r in endpoints), dict(
        rows=len(rows), endpoints=[r.location() for r in endpoints],
        solvers=sorted({r.solver for r in rows}))


def decide(prices, work, limit_ms):
    lower, upper = prices
    limit_ns = limit_ms * 1_000_000
    if lower * work > limit_ns:
        return "TLE"
    if upper * work <= limit_ns:
        return "AC"
    return "defer"


def outcome(truth, choice):
    if choice == "defer":
        return "defer"
    return ("correct_" if choice == truth else "false_") + choice


def group_outcome(truths, choices):
    if len(set(truths)) > 1:
        return "defer_on_mixed_native" if set(choices) == {"defer"} else "issued_on_mixed_native"
    if len(set(choices)) > 1:
        return "mixed_route"
    return outcome(truths[0], choices[0])


def zero_error_ceiling(groups):
    """Optimistic in-sample cell coverage of one interval shared by a problem."""
    rows = [r for group in groups for r in group]
    # A mixed-native cell must defer all three calls. Each such row constrains
    # both sides, even if its own observed verdict was compatible with issuance.
    mixed = [r for group in groups if len({v.verdict for v in group}) > 1 for r in group]
    def ratio(row):
        return Fraction(row.limit_ms * 1_000_000, row.work)

    ac_boundary = min([r for r in rows if r.verdict == "AC"] + mixed, key=ratio)
    tle_boundary = max([r for r in rows if r.verdict == "TLE"] + mixed, key=ratio)
    lower_max, upper_min = ratio(ac_boundary), ratio(tle_boundary)
    if lower_max > upper_min:
        # The observed ratios are separable at a common price.
        price = (lower_max + upper_min) / 2
        prices = (price, price)
    else:
        # The upper threshold must be strictly above the largest native TLE
        # ratio. The next observed ratio, if any, is the first possible AC.
        larger = [ratio(r) for r in rows if ratio(r) > upper_min]
        prices = (lower_max, min(larger) if larger else upper_min + 1)
    cells, requests = Counter(), Counter()
    for group in groups:
        truth = [r.verdict for r in group]
        choices = [decide(prices, r.work, r.limit_ms) for r in group]
        cells[group_outcome(truth, choices)] += 1
        requests.update(outcome(t, c) for t, c in zip(truth, choices, strict=True))
    require(not any(k.startswith("false_") for k in requests) and not cells["issued_on_mixed_native"],
            "ceiling did not exclude erroneous issuance")
    return dict(cells=cells, requests=requests, max_lower=str(lower_max), strict_min_upper=str(upper_min),
                limiting_rows=[ac_boundary.location(), tle_boundary.location()])


def replay():
    require(hashlib.sha256((HERE / "protocol.json").read_bytes()).hexdigest() ==
            "9710448688bb6c04abe609db625df72f8822e00dd823178ee673e14d34f75f25", "different split")
    require(hashlib.sha256((HERE.parent / "gce-v13-edit-live/plan.json").read_bytes()).hexdigest() ==
            "ca1e3cf0ea83cb601409398bc9f1c1f2c59b3d8d5056d3a581d9c754993e8fef", "different edit prices")
    rows, manifests = load()
    plan = read(HERE.parent / "gce-v13-edit-live/plan.json")
    edit = tuple(Fraction(plan[k]) for k in ("lower", "upper"))
    training = defaultdict(list)
    for r in rows:
        if r.phase == "primary" and r.ample and (
            r.study == "coin-reference" or (r.study == "paired-reference" and r.size == 2_097_152)
        ):
            training[r.family].append(r)

    # Input equality uses raw stdin, since different coin studies renamed identical inputs.
    input_hashes = {k: {r.stdin_hash for r in records} for k, records in training.items()}
    holdouts = defaultdict(list)
    for r in rows:
        if r.ample or r.stdin_hash in input_hashes[r.family] or r.study == "coin-reference":
            continue
        if r.study == "paired-reference" and (r.phase != "repeat" or r.size != 16_777_216):
            continue
        holdouts[r.study, r.phase, r.family, r.input_name, r.size, r.solver, r.limit_ms].append(r)

    rates = {}
    by_panel = defaultdict(lambda: defaultdict(lambda: dict(cells=Counter(), requests=Counter())))
    total = {m: dict(cells=Counter(), requests=Counter()) for m in MODELS}
    witnesses = defaultdict(dict)
    for key, group in sorted(holdouts.items()):
        study, phase, family, name, size, solver, limit = key
        first = group[0]
        require(len(group) == 3 and len({r.index for r in group}) == 3, "incomplete held-out triplicate")
        other = [r for r in training[family] if r.elf != first.elf]
        trusted = [r for r in other if r.solver == TRUSTED[family]]
        require(all(r.boot != first.boot and r.stdin_hash != first.stdin_hash for r in other),
                "overlapping boot or input")
        prices = {"edit": edit}
        target = family + "/" + solver
        for model, source in (("reference_only", trusted), ("other_implementations", other)):
            prices[model], receipt = interval(source)
            record = dict(**receipt, prices=[str(p) for p in prices[model]])
            previous = rates.setdefault(target, {}).setdefault(model, record)
            require(previous == record, "calibration changed within a held-out solver")

        panel = f"{study}/{phase}/{family}"
        truths = [r.verdict for r in group]
        for model in MODELS:
            choices = [decide(prices[model], r.work, limit) for r in group]
            counts = Counter(outcome(t, c) for t, c in zip(truths, choices, strict=True))
            cell = group_outcome(truths, choices)
            for bucket in (by_panel[panel][model], total[model]):
                bucket["requests"].update(counts)
                bucket["cells"][cell] += 1
            if cell.startswith("false_") and cell not in witnesses[model]:
                witnesses[model][cell] = dict(input=name, size=size, solver=solver, limit_ms=limit,
                    rows=[r.location() for r in group], work=[r.work for r in group],
                    native_cpu_ns=[r.cpu_ns for r in group],
                    prices=[str(p) for p in prices[model]])
    ceilings = {family: zero_error_ceiling([g for g in holdouts.values() if g[0].family == family])
                for family in TRUSTED}
    return dict(retrospective_zero_error_ceiling=ceilings, raw_archive_sha256=manifests, source_receipts=len(rows), training_ample={k: len(v) for k, v in training.items()},
                edit_prices=[str(p) for p in edit], prices_by_held_out_solver=rates,
                evaluated_requests=sum(len(group) for group in holdouts.values()), evaluated_cells=len(holdouts),
                total=total, panels=by_panel, unanimous_error_examples=dict(witnesses))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    result = replay()
    if args.verify:
        require(result == read(HERE / "results.json"), "different work-price holdout results")
        print(f"Verified {result['evaluated_requests']} bounded observations in {result['evaluated_cells']} holdout cells.")
    else:
        print(json.dumps(result, indent=2))
