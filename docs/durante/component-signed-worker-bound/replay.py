"""Bound ordinary worker-time extrapolation, allowing every coefficient either sign."""

import argparse
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
import importlib.util
from io import BytesIO
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "component-long-mixed100"
CHECKSUMS = {
    "evidence/cloud/http.jsonl.xz": "3dcddcf36575c1288fd0fe865b74f50a21ada367fa2e5b75f47b8922a4d5b649",
    "results.json": "3551fa7c51a9090578399cc3f4f0b7c3a46f8cb1ca1e51d7948b0e4ae9a9c7a9",
    "request-manifest.json": "f3efc0e67be22870f8049a0d000941d53977c4e4a94ea6361be8518b0e90b730",
}


def module(name, relpath):
    spec = importlib.util.spec_from_file_location(name, HERE.parent / relpath)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


common = module("mixed_ordinary_evidence", "component-corpus100/score.py")
solve = module("exact_clock_basis", "v13-counter-price-bound/replay.py").solve


def observations():
    for name, expected in CHECKSUMS.items():
        assert sha256((SOURCE / name).read_bytes()).hexdigest() == expected
    meta = {r["case_id"]: r for r in common.read(SOURCE / "request-manifest.json")["cases"]}
    reference = common.read(SOURCE / "results.json")["cases"]
    assert set(meta) == set(reference) and len(meta) == 100
    workers = {w["slot"]: w["instance"] for w in common.read(SOURCE / "evidence/cloud/enrollment.json")}
    slots = defaultdict(lambda: defaultdict(list))
    for receipt in common.lines(SOURCE / "evidence/cloud/http.jsonl.gz"):
        if receipt["path"] != "/execute":
            continue
        k, s = receipt["phase"], receipt["slot"]
        assert receipt["expected_instance"] == receipt["response_instance"] == workers[s]
        assert receipt["http_status"] == 200 and receipt["request_sha256"] == meta[k]["request_sha256"]
        body = receipt["response_body"].encode()
        assert sha256(body).hexdigest() == receipt["response_sha256"]
        a = common.require_match(common._terminal(BytesIO(body)), meta[k])
        u = a["wait_user_ns"] - a["rusage_baseline_user_ns"]
        t = a["wait_system_ns"] - a["rusage_baseline_system_ns"]
        assert min(u, t) >= 0 and u+t == a["wait_target_ns"] and receipt["rep"] == len(slots[k][s])
        slots[k][s].append((u+t, u, t))
    rows = {}
    for k, ref in reference.items():
        runs = ref["gce_samples_ns"]
        assert ref["valid_reference"] and len(runs) == 7 and ref["gce_median_ns"] == median(runs)
        assert set(slots[k]) == set(range(5)) and all(len(v) == 3 for v in slots[k].values())
        totals, user, system = zip(*([median(a) for a in zip(*slots[k][s], strict=True)] for s in range(5)), strict=True)
        rows[k] = dict(total=totals, total_offset=(*totals, 1), split_offset=(*user, *system, 1),
                       native=meta[k]["language"] in ("CPP20", "RUST2024"), runs=runs)
    return rows


def inequalities(rows, model, flexible):
    terms = {}
    for k, row in sorted(rows.items()):
        times = row["runs"]
        for sign in (1, -1):
            bound = (max(times) if sign == 1 else min(times)) if flexible else median(times)
            terms[k, sign] = [Fraction(sign*x, bound) for x in row[model]]
    return terms


def locate(terms):
    import numpy as np
    from scipy.optimize import linprog

    a = np.array(list(terms.values()), dtype=float)
    scale = abs(a).max(axis=0)
    constraints = np.column_stack((a / scale, -np.ones(len(a))))
    b = [sign for _, sign in terms]
    fit = linprog([0]*len(scale) + [1], A_ub=constraints, b_ub=b, bounds=(None, None), method="highs")
    assert fit.success
    return [key for key, marginal in zip(terms, fit.ineqlin.marginals, strict=True) if marginal < -1e-9]


def prove(terms, hints):
    keys = [tuple(key) for key in hints]
    a = [terms[key] for key in keys]
    signs = [s for _, s in keys]
    assert len(a) == len(a[0])+1 and len(set(keys)) == len(keys)
    # For active constraints, sign * (price / reference - 1) equals the radius.
    *prices, radius = solve([[*row, -1] for row in a], signs)
    assert radius >= 0
    assert all(sum(x*p for x, p in zip(row, prices, strict=True)) - s <= radius for (_, s), row in terms.items())
    # A nonnegative unit-mass combination cancels each freely signed price exactly.
    mass = solve([*zip(*a, strict=True), [1]*len(a)], [0]*len(prices) + [1])
    assert min(mass) >= 0 and sum(mass) == 1 and -sum(m*s for m, s in zip(mass, signs, strict=True)) == radius
    assert all(sum(m*x for m, x in zip(mass, col, strict=True)) == 0 for col in zip(*a, strict=True))
    return dict(radius=radius.as_integer_ratio(), worst_pct=float(100*radius), prices=[p.as_integer_ratio() for p in prices],
                active=[[k, s, m.as_integer_ratio()] for (k, s), m in zip(keys, mass, strict=True)])


def report(fit):
    rows = observations()
    previous = {} if fit else common.read(HERE / "results.json")
    results = {}
    for name, subset in (("native40", {k:v for k,v in rows.items() if v["native"]}), ("all100", rows)):
        assert len(subset) == (40 if name == "native40" else 100)
        for model in ("total", "total_offset", "split_offset"):
            for flexible in (False, True):
                key = "/".join((name, model, "range" if flexible else "median"))
                terms = inequalities(subset, model, flexible)
                hints = locate(terms) if fit else [r[:2] for r in previous[key]["active"]]
                results[key] = prove(terms, hints)
    return results


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("verification requires Python assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fit", action="store_true", help="locate candidate active inequalities using SciPy")
    print(json.dumps(report(parser.parse_args().fit), indent=2, sort_keys=True))
