"""Compare one clock on sealed ordinary launches and on the new placements."""
import argparse
from collections import defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from statistics import median

import score

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parent
PRODUCT = STUDIES / "component-live-clock"
REPEAT = STUDIES / "component-repeat-live"
OLD = "cloud-product-final"


def digest(data):
    return sha256(data).hexdigest()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


archive = load("component_targets", STUDIES / "component-control-targets/replay.py")
controls = archive.module(STUDIES / "component-control-transfer/replay.py")


def measurements(targets, boot, reference, cases):
    rates = {slot: controls.fit(reference, samples, tuple(reference)) for slot, _, samples in boot}
    return {case: {model: score.fleet({s: targets[case, s][:3] for s in rates}, rates, target=model == "target")
                   for model in ("whole", "target")} for case in cases}


def sealed(label, case_order, plan, reference):
    folder = STUDIES / controls.STUDIES[label]
    targets = archive.verified_targets(folder, controls, label, case_order, plan)
    return measurements(targets, controls.receipts(folder, label, reference), reference, case_order)


def calibration():
    plan = archive.read(PRODUCT / "registration.json", archive.PRODUCT_REG)
    truth = archive.verified_native(PRODUCT, plan)
    reference = controls.references(PRODUCT / "evidence/cloud")
    original = sealed(OLD, plan["case_order"], plan, reference)
    training = {case: truth[case] for case in original if score.training_case(case)}
    assert len(training) == 16
    prices = {model: score.scale({case: original[case][model] for case in training}, training)
              for model in ("whole", "target")}
    return plan, truth, reference, original, prices


def summarize(rows):
    errors = {case: row["ratio"] - 1 for case, row in rows.items()}
    worst = max(errors, key=lambda case: abs(errors[case]))
    return dict(count=len(rows), within_30=sum(abs(e) <= Fraction(3, 10) for e in errors.values()),
                median_absolute_pct=float(100 * median(map(abs, errors.values()))),
                worst_case=worst, worst_signed_pct=float(100 * errors[worst]))


def compare(observed, prices, truth):
    result = {}
    for model in score.METHODS:
        base = model.split("_")[0]
        price = prices[base] if model.endswith("_scaled") else 1
        rows = {case: dict(estimate_ns=vals[base] * price, gce_ns=truth[case],
                           ratio=vals[base] * price / truth[case]) for case, vals in observed.items()}
        groups = {"all": summarize(rows)}
        for group, pred in (("fit_algorithms", True), ("unseen_by_fit", False)):
            part = {case: row for case, row in rows.items() if score.training_case(case) == pred}
            if part:
                groups[group] = summarize(part)
        result[model] = {"summary": groups, "cases": rows}
    return result


def fresh(plan, reference, reg):
    evidence = HERE / "evidence"
    manifest = json.loads((evidence / "sha256.json").read_bytes())
    files = {"http.jsonl.gz", "enrollment.json", "independent-deletion.json", "block-decisions.json"}
    assert set(manifest) == files
    for name in files:
        archive.checked((evidence / name).read_bytes(), manifest[name], name)
    workers = json.loads((evidence / "enrollment.json").read_bytes())
    nonces = [w["instance"] for w in workers]
    deleted = json.loads((evidence / "independent-deletion.json").read_bytes())
    assert len(workers) == len(deleted) == len(set(nonces)) == 5
    original_nonces = set()
    for label in controls.COHORTS:
        prior = archive.read(STUDIES / controls.STUDIES[label] / "enrollment.json", controls.INPUTS[label][1])
        original_nonces.update(w["instance"] for w in prior)
    assert not original_nonces.intersection(nonces)
    for slot, (worker, cleanup) in enumerate(zip(workers, deleted, strict=True)):
        assert worker["slot"] == cleanup["slot"] == slot and worker["uid"] == cleanup["uid"]
        assert worker["freeze"] == "0a2639ec2e43b625c905f430fd439512891f8f6c"
        assert worker["settings"] == dict(cpu="1", memory="2Gi", boost=False, gen2=True,
                                          concurrency=1, max_instances=1, operator_profile="standard-v1")
        assert worker["install"]["pinned_cpu"] == min(worker["install"]["available_affinity"])
        assert worker["service"] == cleanup["name"] and cleanup["deleted_http"] == 404
        assert len(worker["revisions"]) == 1 and cleanup["revisions"] == [dict(worker["revisions"][0], deleted_http=404)]
        assert worker["install"]["server_sha256"] == plan["server_sha256"]
        assert worker["install"]["runtime_sha256"] == plan["runtime_bundle_sha256"]
        assert worker["install"]["panel_sha256"] == plan["calibration_panel_sha256"]

    raw = gzip.decompress((evidence / "http.jsonl.gz").read_bytes())
    records = [json.loads(line) for line in raw.splitlines()]
    original_raw = gzip.decompress((PRODUCT / "evidence/cloud/http.jsonl.gz").read_bytes())
    archive.checked(original_raw, controls.INPUTS[OLD][0], "original packet")
    wire = defaultdict(set)
    for line in original_raw.splitlines():
        row = json.loads(line)
        if row["path"] == "/execute" and row["scenario"] == "sdk/" + row["case"]:
            wire[row["case"]].add(row["request_sha256"])
    targets = defaultdict(list)
    phases = []
    for index, row in enumerate(records, 1):
        slot, path, case = row["slot"], row["path"], row["phase"]
        assert row["ordinal"] == index and row["response_instance"] == nonces[slot]
        if path == "/internal/worker-instance":
            assert row["expected_instance"] is None and row["http_status"] == 204
            continue
        assert row["expected_instance"] == nonces[slot] and row["http_status"] == 200
        if path == "/internal/clock-probes":
            assert case == "warmup"
            continue
        assert path == "/execute" and row["block"] == 0 and case in reg["case_order"]
        if not phases or phases[-1] != case:
            phases.append(case)
        assert row["rep"] == len(targets[case, slot]) and row["rep"] < 3
        assert wire[case] == {row["request_sha256"]}
        assert row["stdout_sha256"] == plan["cases"][case]["expected_sha256"]
        term = row["terminal"]
        assert term["status"] == "Accepted" and term["exit_code"] == 0 and term["verdict_source"] == "stdout"
        audit = term["cpu_accounting"]
        assert audit["selected_source"] == "wait_rusage" and 0 < audit["wait_target_ns"] == term["cpu_time_ns"] <= 12_000_000_000
        targets[case, slot].append(audit)
    assert phases == reg["case_order"] and len(targets) == 160 and all(len(t)==3 for t in targets.values())
    controls.INPUTS["fresh"] = (digest(raw), manifest["enrollment.json"])
    controls.STUDIES["fresh"] = "fresh"
    result = measurements(targets, controls.receipts(evidence, "fresh", reference), reference, phases)
    sdk = json.loads((evidence / "block-decisions.json").read_bytes())
    assert [d["case"] for d in sdk] == phases
    for d in sdk:
        assert d["restarts"] == 0 and d["instances"] == nonces and d["launches"] == 15 and d["block"] == 0
        assert d["status"] == "Accepted" and Fraction(*d["reference_cpu_ns"]) == result[d["case"]]["whole"]
    return result


def replay():
    reg = json.loads((HERE / "registration.json").read_bytes())
    plan, truth, reference, original, prices = calibration()
    assert {k: list(v.as_integer_ratio()) for k, v in prices.items()} == reg["factors"]
    assert reg["score_sha256"] == digest((HERE / "score.py").read_bytes())
    repeat = archive.read(REPEAT / "registration.json", archive.REPEAT_REG)
    archived = {OLD: compare(original, prices, truth)}
    for short in ("a", "b"):
        label = "cloud-repeat-" + short
        observed = sealed(label, repeat["case_order_by_cohort"][short], plan, reference)
        archived[label] = compare(observed, prices, truth)
    observed = fresh(plan, reference, reg)
    return dict(factors=reg["factors"], archived=archived, fresh=compare(observed, prices, truth))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training-only", action="store_true")
    args = parser.parse_args()
    if args.training_only:
        print(json.dumps({k: v.as_integer_ratio() for k,v in calibration()[-1].items()}, sort_keys=True))
    else:
        print(json.dumps(replay(), indent=2, sort_keys=True, default=lambda f: f.as_integer_ratio()))
