"""Reconstruct both frozen prices from the same ordinary HTTP and pinned-CPU receipts."""

from collections import defaultdict
from fractions import Fraction
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


candidate = load("duration_user_price", HERE / "price.py")
paired = load("long_native_receipts", HERE.parent / "component-long-native/replay.py")


def estimates(folder, baseline):
    common = paired.common
    path = folder / "evidence/cloud"
    meta = {r["case_id"]: r for r in common.read(folder / "request-manifest.json")["cases"]}
    reference = common.read(HERE.parents[2] / "python/aonohako/component_reference.json")["medians"]
    observations = defaultdict(lambda: defaultdict(list))
    rates = {}
    for row in common.lines(path / "http.jsonl.gz"):
        case, slot = row["phase"], row["slot"]
        if row["path"] == "/internal/clock-probes" and row.get("http_status") == 200:
            ctrl = json.loads(row["response_body"])
            rates[slot] = common._scales(reference, ctrl["probes"], ctrl["component_probes"]).user
        if row["path"] == "/execute" and "estimate_ns" in baseline["cases"][case]:
            term = common._terminal(BytesIO(row["response_body"].encode()))
            observations[case][slot].append(common.require_match(term, meta[case]))
    for case, row in baseline["cases"].items():
        if "estimate_ns" in row:
            yield case, candidate.price(Fraction(*row["estimate_ns"]), Fraction(*row["raw"]["estimate_ns"]),
                                        observations[case], rates)


def replay():
    case_sets = []
    for name in ("component-corpus100", "component-corpus100-validation", "component-corpus100-confirmation",
                 "component-corpus100-startup", "component-long-native", HERE.name):
        rows = paired.common.read(HERE.parent / name / "request-manifest.json")["cases"]
        hashes = {c["input_sha256"] for c in rows}
        assert len(hashes) == len(rows) and not any(hashes & previous for previous in case_sets)
        case_sets.append(hashes)
    assert len(case_sets[-1]) == 100
    baseline = paired.replay(HERE)
    prices = dict(estimates(HERE, baseline))
    for case, row in baseline["cases"].items():
        row["sustained"] = (paired.metric(prices[case], row["gce_median_ns"])
                            if case in prices else {"within_30": False})
    passed = sum(r["sustained"]["within_30"] for r in baseline["cases"].values())
    baseline.update(sustained_passed=passed, sustained_qualifies=passed == 100 and len(baseline["long_counts"]) == 2)
    return baseline


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("verification requires assertions")
    print(json.dumps(replay(), indent=2, sort_keys=True, allow_nan=False))
