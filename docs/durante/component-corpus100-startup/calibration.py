"""Rebuild the 319 comparison fit and separately replay the third fleet outside that fit."""

import argparse
import json
from fractions import Fraction

from price import REFERENCE_NS, RUNTIME, price
from score import HERE, STUDIES, check_reference, common, features, load_study

archive = load_study("historical_controls", "component-target-page-alignment/analyze.py")


def archived_probes(folder):
    probes = {}
    for row in common.lines(folder / "http.jsonl.gz"):
        if row["path"] == "/internal/clock-probes":
            data = row["body"] if "body" in row else json.loads(row["response_body"])
            totals = data["probes"]
            assert probes.setdefault(row["slot"], totals) == totals
    return probes


def observations():
    references = archive.truth_and_baselines(STUDIES)
    ref = common.read(STUDIES / "component-live-clock/evidence/cloud/component_reference.json")["medians"]
    old_languages = {"jvm": "JAVA21", "beam": "ERLANG", "pypy": "PYPY3", "js": "JAVASCRIPT",
                     "cpp": "CPP20", "rust": "RUST2024"}
    for name, (folder, sha) in archive.JOURNALS.items():
        path = STUDIES / folder
        rates, batches = archive.launches(path, sha, name, ref)
        enrolled = archived_probes(path)
        for case, slots in batches.items():
            lang = old_languages[case.split("-")[0]]
            yield name + "/" + case, references[name, case][0], features(lang, slots, rates, enrolled)
    for name, freeze in (("component-corpus100", common.FREEZE),
                         ("component-corpus100-validation", "b86c76190b6fc66d32502e7d8ea21b9a97bd7091"),
                         ("component-corpus100-confirmation", "49503411012bfab38b414acccf69fdbe37c3b69c")):
        path = STUDIES / name
        reg = common.read(path / "registration.json")
        cases = {c["case_id"]: c for c in common.read(path / "request-manifest.json")["cases"]}
        truth = common.read(path / "results.json")["cases"]
        captured = {}
        def capture(c, slots, rates, probes):
            amounts = features(c["language"], slots, rates, probes)
            captured[c["case_id"]] = amounts
            return price(*amounts)
        common.cloud(reg, cases, folder=path / "evidence/cloud", freeze=freeze, case_price=capture)
        assert set(captured) == set(cases)
        for case, amounts in captured.items():
            yield name + "/" + case, truth[case]["gce_ns"], amounts


def fit(rows, strength):
    import numpy as np
    from scipy.optimize import linprog
    design, boot = [], []
    for _, truth, (raw, a2, a3, m2, lang, b) in rows:
        h = min(1, Fraction(b, raw)) if b else 0
        g = min(1, Fraction(raw, b)) * REFERENCE_NS[RUNTIME[lang]] if b else 0
        design.append([float((1 - strength * h) * t / truth) for t in (a2, a3, m2, 1000000)])
        boot.append(float(strength * g / truth))
    x = np.array(design)
    z = np.array(boot)
    constraints = np.column_stack((np.vstack((x, -x)), -np.ones(2 * len(x))))
    target = np.r_[1 - z, z - 1]
    sol = linprog([0, 0, 0, 0, 1], A_ub=constraints, b_ub=target, bounds=(0, None), method="highs")
    if not sol.success:
        raise ValueError(sol.message)
    return dict(weights=sol.x[:3].tolist(), intercept_ms=float(sol.x[3]), worst_pct=100 * float(sol.x[4]))


def result(refit):
    check_reference(common.read(HERE / "registration.json")["ordinary_probe_reference_sha256"])
    rows = list(observations())
    assert len(rows) == len({r[0] for r in rows}) == 419
    out = {}
    for group, subset in (("archived119", rows[:119]), ("first100", rows[119:219]), ("second100", rows[219:319]),
                          ("training319", rows[:319]), ("third100_outside_fit", rows[319:])):
        errors = {case: price(*vals) / truth - 1 for case, truth, vals in subset}
        worst = max(errors, key=lambda c: abs(errors[c]))
        out[group] = dict(count=len(errors), passed=sum(abs(v) <= Fraction(3, 10) for v in errors.values()),
                          worst=worst, worst_error_pct=float(100 * errors[worst]),
                          misses={c: float(v * 100) for c, v in errors.items() if abs(v) > Fraction(3, 10)})
    if refit:
        out["fit"] = {str(n / 4): fit(rows[:319], Fraction(n, 4)) for n in range(5)}
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--refit", action="store_true")
    print(json.dumps(result(ap.parse_args().refit), sort_keys=True, indent=2, allow_nan=False))
