"""Reconstruct all 319 earlier CPU comparisons and reproduce the memory-share fit."""

import argparse
import importlib.util
import json
from fractions import Fraction
from statistics import median

from price import estimate
from score import HERE, SHARED, common, components

STUDIES = HERE.parent
spec = importlib.util.spec_from_file_location("archived_page_model", STUDIES / "component-target-page-alignment/analyze.py")
archived = importlib.util.module_from_spec(spec)
spec.loader.exec_module(archived)


def observations():
    truth = archived.truth_and_baselines(STUDIES)
    ref = common.read(STUDIES / "component-live-clock/evidence/cloud/component_reference.json")["medians"]
    for group, (relative, sha) in archived.JOURNALS.items():
        rates, by_case = archived.launches(STUDIES / relative, sha, group, ref)
        for name, slots in by_case.items():
            yield f"{group}/{name}", truth[group, name][0], *components(slots, rates)
    for directory, freeze, expected_count in (
        (SHARED.parent, common.FREEZE, 100),
        (STUDIES / "component-corpus100-validation", "b86c76190b6fc66d32502e7d8ea21b9a97bd7091", 100),
    ):
        reg = common.read(directory / "registration.json")
        meta = {r["case_id"]: r for r in common.read(directory / "request-manifest.json")["cases"]}
        refs = common.read(directory / "results.json")["cases"]
        observations = []
        def capture(slots, rates):
            pair = components(slots, rates)
            observations.append(pair)
            return estimate(*pair)
        common.cloud(reg, meta, folder=directory / "evidence/cloud", freeze=freeze, completed_launches=capture)
        assert len(observations) == expected_count
        for name, pair in zip(reg["case_order"], observations, strict=True):
            yield directory.name + "/" + name, refs[name]["gce_ns"], *pair


def result(refit):
    rows = list(observations())
    assert len(rows) == len({k for k, *_ in rows}) == 319
    report = {}
    for group, subset in (("earlier", rows[:119]), ("first100", rows[119:219]), ("second100", rows[219:]), ("combined", rows)):
        e = {name: estimate(a, m) / truth - 1 for name, truth, a, m in subset}
        worst = max(e, key=lambda name: abs(e[name]))
        report[group] = dict(count=len(e), passed=sum(abs(v) <= Fraction(3, 10) for v in e.values()),
                             worst=worst, worst_error_pct=float(100 * e[worst]))
    if refit:
        import numpy as np
        from scipy.optimize import linprog

        x = []
        for _, truth, adjusted, memory in rows:
            a2, a3 = sorted(map(median, adjusted))[1:3]
            m2 = sorted(map(median, memory))[1]
            x.append([float(v / truth) for v in (a2, a3, m2, 1000000)])
        x = np.array(x)
        one = np.ones(len(x))
        constraints = np.column_stack((np.vstack((x, -x)), -np.ones(2 * len(x))))
        sol = linprog([0, 0, 0, 0, 1], A_ub=constraints, b_ub=np.r_[one, -one], bounds=(0, None), method="highs")
        if not sol.success:
            raise RuntimeError(sol.message)
        report["refit"] = dict(weights=sol.x[:3].tolist(), intercept_ms=sol.x[3], worst_pct=100 * sol.x[4])
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--refit", action="store_true")
    print(json.dumps(result(ap.parse_args().refit), indent=2, sort_keys=True))
