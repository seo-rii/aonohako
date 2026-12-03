"""Backfill the pre-holdout sustained estimate on the 519 published comparisons and the 12-case pilot."""

from fractions import Fraction
import json

from replay import HERE, candidate, estimates, paired


def development():
    common = paired.common
    studies = HERE.parent
    startup = paired.startup
    calibration = startup.load_study("startup_development", "component-corpus100-startup/calibration.py")
    archived = calibration.archive
    historical = archived.truth_and_baselines(studies)
    reference = common.read(studies / "component-live-clock/evidence/cloud/component_reference.json")["medians"]
    langs = {"cpp": "CPP20", "rust": "RUST2024", "jvm": "JAVA21", "beam": "ERLANG",
             "js": "JAVASCRIPT", "pypy": "PYPY3"}
    groups = {}
    def value(lang, slots, rates, probes, truth):
        features = startup.features(lang, slots, rates, probes)
        result = candidate.price(startup.price(*features), features[0], slots, {s: scale[0] for s, scale in rates.items()})
        return paired.metric(result, truth)
    for group, (name, sha) in archived.JOURNALS.items():
        folder = studies / name
        rates, cases = archived.launches(folder, sha, group, reference)
        probes = calibration.archived_probes(folder)
        groups[group] = {name: value(langs[name.split("-")[0]], slots, rates, probes, historical[group, name][0])
                         for name, slots in cases.items()}
    assert sum(map(len, groups.values())) == 119
    for name in ("component-corpus100", "component-corpus100-validation", "component-corpus100-confirmation",
                 "component-corpus100-startup"):
        folder = studies / name
        reg = common.read(folder / "registration.json")
        meta = {r["case_id"]: r for r in common.read(folder / "request-manifest.json")["cases"]}
        truth = common.read(folder / "results.json")["cases"]
        capture = {}
        def collect(case, slots, rates, probes):
            key = case["case_id"]
            record = value(case["language"], slots, rates, probes, truth[key]["gce_ns"])
            capture[key] = record
            return Fraction(*record["estimate_ns"])
        cloud = folder / "evidence/cloud"
        common.cloud(reg, meta, folder=cloud, freeze=common.read(cloud / "verified-inputs.json")["freeze"],
                     case_price=collect)
        assert set(capture) == set(meta) and len(capture) == 100
        groups[name] = capture
    pilot = studies / "component-long-native"
    records = common.read(pilot / "results.json")
    groups[pilot.name] = {name: paired.metric(price, records["cases"][name]["gce_median_ns"])
                          for name, price in estimates(pilot, records)}
    assert len(groups[pilot.name]) == 12
    summary = {}
    for group, cases in groups.items():
        worst = max(cases, key=lambda k: abs(cases[k]["signed_error_pct"]))
        summary[group] = dict(cases=len(cases), within_30=sum(v["within_30"] for v in cases.values()),
                              worst_case=worst, worst_signed_error_pct=cases[worst]["signed_error_pct"])
    return summary


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("verification requires assertions")
    print(json.dumps(development(), indent=2, sort_keys=True))
