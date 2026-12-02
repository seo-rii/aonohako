"""Reconstruct and optionally refit the calibration data without using validation outcomes."""

import argparse
import importlib.util
import json
from collections import Counter
from fractions import Fraction
from statistics import median

from price import estimate
from score import SHARED, common

STUDIES = SHARED.parents[1]
spec = importlib.util.spec_from_file_location("page_model", STUDIES / "component-target-page-alignment/analyze.py")
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)


def features(rates, slots):
    raw, adjusted = [], []
    for i in range(5):
        group = slots[i]
        assert len(group) == 3
        raw.append(median(a["wait_target_ns"] for a in group))
        adjusted.append(median(old.launch_prices(a, rates[i], Counter())[0][1] for a in group))
    return raw, adjusted


def observations():
    truth = old.truth_and_baselines(STUDIES)
    controls = common.read(STUDIES / "component-live-clock/evidence/cloud/component_reference.json")["medians"]
    for group, (path, sha) in old.JOURNALS.items():
        rates, cases = old.launches(STUDIES / path, sha, group, controls)
        for name, slots in cases.items():
            yield f"{group}/{name}", truth[group, name][0], *features(rates, slots)
    s = SHARED.parent
    original = common.read(s / "results.json")["cases"]
    rows = {r["case_id"]: r for r in common.read(s / "request-manifest.json")["cases"]}
    reg = common.read(s / "registration.json")
    observed = []
    def capture(raw, adjusted):
        observed.append((raw, adjusted))
        return estimate(raw, adjusted)
    common.cloud(reg, rows, folder=s / "evidence/cloud", completed_price=capture)
    for name, (raw, adjusted) in zip(reg["case_order"], observed, strict=True):
        yield f"corpus100/{name}", original[name]["gce_ns"], raw, adjusted


def result(refit=False):
    rows = list(observations())
    assert len(rows) == len({k for k, *_ in rows}) == 219
    groups = {}
    for label, subset in (("earlier", rows[:119]), ("corpus100", rows[119:]), ("combined", rows)):
        err = {k: estimate(raw, adjusted) / ref - 1 for k, ref, raw, adjusted in subset}
        worst = max(err, key=lambda k: abs(err[k]))
        groups[label] = {"count": len(err), "passed": sum(abs(e) <= Fraction(3, 10) for e in err.values()),
                         "worst": worst, "worst_error_pct": float(100 * err[worst])}
    if refit:
        import numpy as np
        from scipy.optimize import linprog

        # Coefficients are dimensionless for the three prices; fit the intercept in ms.
        x = np.array([[float(v / ref) for v in (sorted(r)[1], *sorted(a)[1:3], 1000000)] for _, ref, r, a in rows])
        one = np.ones(len(x))
        a_ub = np.column_stack((np.vstack((x, -x)), -np.ones(2 * len(x))))
        fit = linprog([0, 0, 0, 0, 1], A_ub=a_ub, b_ub=np.r_[one, -one], bounds=(0, None), method="highs")
        if not fit.success:
            raise RuntimeError(fit.message)
        groups["refit"] = {"weights": fit.x[:3].tolist(), "intercept_ms": fit.x[3], "worst_pct": 100 * fit.x[4]}
    return groups


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--refit", action="store_true")
    print(json.dumps(result(ap.parse_args().refit), indent=2, sort_keys=True))
