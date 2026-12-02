"""Compare three fixed calibrations retrospectively on archived ordinary targets."""
import argparse
from collections import defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from statistics import median


HERE = Path(__file__).resolve().parent
CONTROLS_DEFAULT = HERE.parent / "component-control-transfer/replay.py"
STUDIES_DEFAULT = HERE.parent
CONTROL_SOURCE = "e40f50254d85208f1b3ed8c044b191e8630be3ae4f55269c9e5823c80fe7d0fe"
PRODUCT_REG = "b499abca0eb4353941b419869cf04669017b646762fbb21c67929eb7ce193c9f"
REPEAT_REG = "acb269715bf6b83b79cb3ddaf43d5c3ecdec3102191ee094d1dedaec7b7815fb"
GCE_AUDIT = "ea6b8b40ef4d05e6984bd9b8b9672e16fc795c4ba67b7ee8aa7b2b330d80369c"
GCE_TRIALS = "bfd312f4438c31da920f7ef4e4aa2220e26f536b402668ac5d2ee3633dd797b1"
PAGE_PRICE = Fraction(13_852_773, 9_344)
COHORTS = ("cloud-product-final", "cloud-repeat-a", "cloud-repeat-b")
MODELS = ("split", "pooled", "equal_blend")


def digest(data):
    return sha256(data).hexdigest()


def checked(data, expected, desc):
    if digest(data) != expected:
        raise ValueError(f"changed evidence: {desc}")
    return data


def read(file, expected):
    return json.loads(checked(file.read_bytes(), expected, file.name))


def module(path):
    checked(path.read_bytes(), CONTROL_SOURCE, "fixed probe calibration source")
    definition = importlib.util.spec_from_file_location("fixed_control_fit", path)
    control = importlib.util.module_from_spec(definition)
    definition.loader.exec_module(control)
    return control


def rank2(values):
    assert len(values) == 5
    return sorted(values)[1]


def scale_pair(c, model):
    if model == "split":
        return c["user_ns"], c["system_ns"]
    if model == "pooled":
        return (c["cpu_ns"],) * 2
    if model == "equal_blend":
        return (c["user_ns"] + c["cpu_ns"]) / 2, (c["system_ns"] + c["cpu_ns"]) / 2
    raise ValueError(model)


def estimate(audit, rates):
    user_weight, kernel_weight = rates
    pages = min(audit["wait_minor_faults"], Fraction(audit["wait_max_rss_kb"], 4))
    return user_weight * audit["wait_user_ns"] + max(
        0, kernel_weight * audit["wait_system_ns"] - PAGE_PRICE * pages,
    )


def verified_native(product_path, registration):
    folder = product_path / "evidence/gce"
    audit = read(folder / "audit.json", GCE_AUDIT)
    raw = checked(gzip.decompress((folder / "trials.jsonl.gz").read_bytes()), GCE_TRIALS, "ordinary native CPU trace")
    assert audit["receipts_sha256"]["trials.jsonl"] == GCE_TRIALS and audit["cleanup"] == {"disks": 404, "instances": 404}
    assert audit["rows"] == 224 and audit["qualifying_cases"] == 32
    assert audit["artifacts_sha256"] == registration["compiler_artifacts_sha256"]
    grouped = defaultdict(dict)
    for ordinal, line in enumerate(raw.splitlines(), 1):
        row = json.loads(line)
        case, cpu = row["case"], row["cpu_ns"]
        assert row["ordinal"] == ordinal and row["mode"] == "ordinary" and row["valid"] is True
        assert row["status"] == "Accepted" and row["exit_code"] == 0 and row["verdict_source"] == "stdout"
        assert row["worker_nonce"] == audit["worker_nonce"] and row["boot_id"] == audit["boot_id"]
        assert row["artifacts_sha256"] == audit["artifacts_sha256"]
        assert row["stdout_sha256"] == registration["cases"][case]["expected_sha256"] and not row["stdout_truncated"]
        assert row["selected_source"] == "wait_rusage" and type(cpu) is int and cpu > 0
        assert row["wait_user_ns"] + row["wait_system_ns"] - row["rusage_baseline_ns"] == cpu
        assert row["rep"] not in grouped[case]
        grouped[case][row["rep"]] = cpu
    assert set(grouped) == set(registration["case_order"])
    assert all(sorted(orders) == list(range(1, 8)) for orders in grouped.values())
    return {case: median(list(times.values())) for case, times in grouped.items()}


def verified_targets(folder, control, label, cases, registration):
    journal_sha, enrollment_sha = control.INPUTS[label]
    workers = read(folder / "enrollment.json", enrollment_sha)
    raw = checked(gzip.decompress((folder / "http.jsonl.gz").read_bytes()), journal_sha, label + " HTTP journal")
    nonces = [w["instance"] for w in workers]
    parts = ("wait_user_ns", "wait_system_ns", "wait_target_ns", "rusage_baseline_user_ns",
             "rusage_baseline_system_ns", "rusage_baseline_ns", "wait_max_rss_kb", "wait_minor_faults")
    grouped = defaultdict(list)
    is_product = label == "cloud-product-final"
    for ordinal, line in enumerate(raw.splitlines(), 1):
        row = json.loads(line)
        assert row["ordinal"] == ordinal
        if row["path"] != "/execute":
            continue
        if is_product and not row["scenario"].startswith("sdk/"):
            continue
        case = row["case"] if is_product else row["phase"]
        assert case in cases
        assert row["stdout_sha256"] == registration["cases"][case]["expected_sha256"]
        if is_product:
            assert row["scenario"] == "sdk/" + case and row["output_matches_oracle"] is True
            assert row["stdin_sha256"] == registration["cases"][case]["input_sha256"]
            assert row["raw_limit_ms"] == registration["raw_watchdog_ms"]
        else:
            assert row["cohort"] == label[-1] and row["mode"] == "parallel"
        slot = row["slot"]
        assert type(slot) is int and 0 <= slot < 5 and row["expected_instance"] == row["response_instance"] == nonces[slot]
        assert row.get("response_status", row.get("http_status")) == 200
        terminal = row["terminal"]
        cpu = terminal["cpu_time_ns"]
        assert terminal["status"] == "Accepted" and terminal["exit_code"] == 0 and terminal["verdict_source"] == "stdout"
        assert type(cpu) is int and 0 < cpu <= registration["raw_watchdog_ms"] * 1_000_000
        audit = terminal["cpu_accounting"]
        assert audit["selected_source"] == "wait_rusage" and all(type(audit[f]) is int and audit[f] >= 0 for f in parts)
        assert audit["rusage_baseline_user_ns"] <= audit["wait_user_ns"]
        assert audit["rusage_baseline_system_ns"] <= audit["wait_system_ns"]
        assert audit["rusage_baseline_user_ns"] + audit["rusage_baseline_system_ns"] == audit["rusage_baseline_ns"]
        assert audit["wait_user_ns"] + audit["wait_system_ns"] - audit["rusage_baseline_ns"] == audit["wait_target_ns"] == cpu
        records = grouped[case, slot]
        if not is_product:
            assert (row["block"], row["rep"]) == divmod(len(records), 3)
        records.append(audit)
    assert set(grouped) == {(case, slot) for case in cases for slot in range(5)}
    assert all(len(observations) == (3 if is_product else 9) for observations in grouped.values())
    return grouped


def stats(rows):
    worst_key, worst = max(rows, key=lambda x: abs(x[1]))
    return dict(count=len(rows), inside_30=sum(abs(signed) <= 30 for _, signed in rows),
                worst_case=worst_key, worst_signed_error_pct=worst, worst_absolute_error_pct=abs(worst),
                median_absolute_error_pct=median([abs(signed) for _, signed in rows]))


def replay(studies, controls_source):
    control = module(controls_source)
    product = read(studies / "component-live-clock/registration.json", PRODUCT_REG)
    repeat = read(studies / "component-repeat-live/registration.json", REPEAT_REG)
    assert product["compiler_artifacts_sha256"] == repeat["compiler_artifacts_sha256"]
    assert product["raw_watchdog_ms"] == repeat["raw_watchdog_ms"] == 12000
    assert repeat["repeats_per_slot"] == repeat["blocks_per_case"] == 3
    case_orders = {"cloud-product-final": product["case_order"],
                   **{"cloud-repeat-" + s: order for s, order in repeat["case_order_by_cohort"].items()}}
    assert [len(case_orders[k]) for k in COHORTS] == [32, 12, 12]
    native = verified_native(studies / "component-live-clock", product)
    reference = control.references(studies / control.STUDIES["cloud-product-final"])
    assert len(reference) == 24

    pooled = defaultdict(list)
    observations, summaries = {}, {}
    for label in COHORTS:
        folder = studies / control.STUDIES[label]
        boot = control.receipts(folder, label, reference)
        rates = {slot: control.fit(reference, raw, tuple(reference)) for slot, _, raw in boot}
        targets = verified_targets(folder, control, label, case_orders[label], product)
        rows = {}
        for case in case_orders[label]:
            truth = native[case]
            models = {}
            for candidate in MODELS:
                by_slot = [median([estimate(row, scale_pair(rates[slot], candidate)) for row in targets[case, slot][:3]])
                           for slot in range(5)]
                pred = rank2(by_slot)
                error = 100 * (pred / truth - 1)
                models[candidate] = dict(estimate_ns=[pred.numerator, pred.denominator], gce_ns=truth,
                                         signed_error_pct=error, absolute_error_pct=abs(error), passes=abs(error) <= 30)
                pooled[candidate].append((f"{label}/{case}", error))
            rows[case] = models
        summaries[label] = {m: stats([(case, v[m]["signed_error_pct"]) for case, v in rows.items()]) for m in MODELS}
        observations[label] = rows
    assert all(len(v) == 56 for v in pooled.values())
    return dict(
        controls_source_sha256=CONTROL_SOURCE, product_registration_sha256=PRODUCT_REG, repeat_registration_sha256=REPEAT_REG,
        gce_journal_sha256=GCE_TRIALS, gce_audit_sha256=GCE_AUDIT,
        source_receipts={cohort: {"journal_sha256": control.INPUTS[cohort][0], "enrollment_sha256": control.INPUTS[cohort][1]}
                         for cohort in COHORTS}, comparisons_per_model=56, first_touch_price_ns=[PAGE_PRICE.numerator, PAGE_PRICE.denominator],
        omitted="component-parallel-live: two execution modes per case", fit="24 fixed boot controls only",
        combined_summary={m: stats(data) for m, data in pooled.items()}, cohort_summaries=summaries, cases=observations,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--studies-dir", type=Path, default=STUDIES_DEFAULT)
    cli.add_argument("--controls-source", type=Path, default=CONTROLS_DEFAULT)
    args = cli.parse_args()
    print(json.dumps(replay(args.studies_dir, args.controls_source), sort_keys=True,
                     indent=2, default=float, allow_nan=False))
