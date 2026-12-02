"""Compare three predetermined estimators using only sealed fixed boot controls."""
import argparse
from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
import gzip
import json
from pathlib import Path
from statistics import median


BUNDLED_STUDIES = Path(__file__).resolve().parent.parent
STUDIES = {
    "cloud-product-final": "component-live-clock/evidence/cloud",
    "cloud-performance": "component-parallel-live/evidence",
    "cloud-repeat-a": "component-repeat-live/evidence/a",
    "cloud-repeat-b": "component-repeat-live/evidence/b",
}
COMPONENT_SHA256 = "04f032c5bfc667b4a39354afc127634d036326e9aafa0e90167eaadcc793b218"
TOTAL_EXPORT_SHA256 = "458fd8a4c2852187b3d252f4e591c77cd67a0979db7a1246dbea4a976a4d07c5"
# These are the medians of the seven runs in each vector from the pinned
# SDK standard_reference.json export identified above.
TOTAL_MEDIANS_SHA256 = "39be4b51e5f57a5b4e7d82a25f588ee31177262c4d5ca890c28c734a06f51911"
TOTAL_MEDIANS = {
    "beam-rank-long": 194817000,
    "beam-rank-medium": 171899000,
    "beam-rank-short": 169501000,
    "beam-walk-long": 200838000,
    "beam-walk-medium": 172688000,
    "beam-walk-short": 169581000,
    "js-rank-long": 64556000,
    "js-rank-medium": 27218000,
    "js-rank-short": 23146000,
    "js-walk-long": 41676000,
    "js-walk-medium": 27892000,
    "js-walk-short": 23131000,
    "jvm-rank-long": 95000000,
    "jvm-rank-medium": 49690000,
    "jvm-rank-short": 32480000,
    "jvm-walk-long": 72529000,
    "jvm-walk-medium": 55417000,
    "jvm-walk-short": 31652000,
    "pypy-rank-long": 53954000,
    "pypy-rank-medium": 36862000,
    "pypy-rank-short": 31766000,
    "pypy-walk-long": 65805000,
    "pypy-walk-medium": 44149000,
    "pypy-walk-short": 31832000
}
MODELS = ("split", "pooled", "equal_blend")
COHORTS = ("cloud-product-final", "cloud-performance", "cloud-repeat-a", "cloud-repeat-b")
INPUTS = {
    "cloud-product-final": (
        "c7ab9adbb5740a9950f4ff2947014ebdb37626e36d38d8a138389835283617e9",
        "e27c75ff9ab0e123089ccd316afd49127b4276d06a45d699b8f6144166c9b9ae",
    ),
    "cloud-performance": (
        "976f746046d24fc615356e727c06a4ed5cea504cf3d278d6cf86c62db9a39244",
        "1fedf1f56bf7c130f182a474b1bbeb23585a2c7932d52a01493a06c6ae98fb76",
    ),
    "cloud-repeat-a": (
        "d53edab854d663ba01efd8e41ac1c2c2d458a5278624a6ecd80892f613fc0be1",
        "fd3f6fa8f0a4839a3257c0e12fc70ad23670deb0444edf263b33901e6c11d8d8",
    ),
    "cloud-repeat-b": (
        "77e29d9637292a8c508aed308444ebaf89dafbc248a82d4faa1256c48cc607f3",
        "b9b105f36866acea23f3ac2daa93d77378ab33aa4bc92166a5b48d70f007ef1a",
    ),
}
FAMILIES = ("jvm", "beam", "pypy", "js")


def digest(content):
    return sha256(content).hexdigest()


def sha_checked(content, sha, name):
    if digest(content) != sha:
        raise ValueError(f"unexpected digest: {name}")
    return content


def references(folder, total_export=None):
    blob = sha_checked(
        (folder / "component_reference.json").read_bytes(), COMPONENT_SHA256, "component_reference.json"
    )
    values = json.loads(blob)["medians"]
    totals_blob = json.dumps(TOTAL_MEDIANS, sort_keys=True, separators=(",", ":")).encode()
    sha_checked(totals_blob, TOTAL_MEDIANS_SHA256, "pinned total-CPU median vector")
    if total_export is not None:
        original = json.loads(sha_checked(total_export.read_bytes(), TOTAL_EXPORT_SHA256, "standard_reference.json"))
        totals = {
            name: median(rows)
            for name, rows in zip(original["control_keys"], original["reference"], strict=True)
            if len(rows) == 7
        }
        assert totals == TOTAL_MEDIANS
    assert len(values) == 24 and set(values) == set(TOTAL_MEDIANS)
    for key, value in values.items():
        value["cpu_ns"] = TOTAL_MEDIANS[key]
    return values


def receipts(folder, name, controls):
    journal_sha, enrollment_sha = INPUTS[name]
    root = STUDIES[name]
    workers = json.loads(sha_checked(
        (folder / "enrollment.json").read_bytes(), enrollment_sha, f"{root}/enrollment.json"
    ))
    journal_bytes = sha_checked(
        gzip.decompress((folder / "http.jsonl.gz").read_bytes()), journal_sha, f"{root}/http.jsonl.gz after decompression"
    )
    assert [w["slot"] for w in workers] == list(range(5))
    assert len({w["instance"] for w in workers}) == 5
    observed = {}
    for line in journal_bytes.splitlines():
        if b'"/internal/clock-probes"' not in line:
            continue
        row = json.loads(line)
        if row["path"] != "/internal/clock-probes":
            continue
        slot = row["slot"]
        assert type(slot) is int and 0 <= slot < len(workers)
        assert row["expected_instance"] == row["response_instance"] == workers[slot]["instance"]
        assert row.get("response_status", row.get("http_status")) == 200
        payload = row["body"] if "body" in row else json.loads(row["response_body"])
        assert payload["runtime_profile"] == "standard-v1"
        assert payload["reference_sha256"] == "59509e48287d0eefed16f42d13f1fd24bac33166625876ae6d19d60cb369071b"
        assert payload["thp_disabled"] == 1 and payload["pypy_nursery_bytes"] == 4194304
        split, total = payload["component_probes"], payload["probes"]
        assert set(split) == set(total) == set(controls)
        actual = {}
        for key, reps in split.items():
            assert len(reps) == 3
            actual[key] = {field: [r[field] for r in reps] for field in ("user_ns", "system_ns")}
            assert all(type(v) is int and v >= 0 for field in actual[key] for v in actual[key][field])
            assert [r["user_ns"] + r["system_ns"] for r in reps] == total[key]
            assert all(type(v) is int and v > 0 for v in total[key])
            actual[key]["cpu_ns"] = total[key]
        assert slot not in observed or observed[slot] == actual, "cached probe values differ"
        observed[slot] = actual
    assert len(observed) == 5
    return [(slot, workers[slot]["install"]["cpu_model"], observed[slot]) for slot in range(5)]


def fit(reference, actual, names):
    result = {}
    for field in ("user_ns", "system_ns", "cpu_ns"):
        finite = []
        for name in names:
            observed = median(actual[name][field])
            if observed > 0:
                finite.append(Fraction(reference[name][field], observed))
        middle = len(names) // 2
        assert len(finite) > middle, "middle order statistic is censored"
        ordered = sorted(finite)
        result[field] = ordered[middle] if len(names) % 2 else (ordered[middle - 1] + ordered[middle]) / 2
    return result


def predict(samples, rates):
    output = {name: [] for name in MODELS}
    for user, system, total in zip(samples["user_ns"], samples["system_ns"], samples["cpu_ns"], strict=True):
        assert user + system == total
        split = rates["user_ns"] * user + rates["system_ns"] * system
        pooled = rates["cpu_ns"] * total
        for name, value in zip(MODELS, (split, pooled, (split + pooled) / 2), strict=True):
            output[name].append(value)
    return {name: median(values) for name, values in output.items()}


def residual(estimate, observed):
    return 100 * (estimate / observed - 1)


def medians(errors):
    return dict(count=len(errors), signed_median=median(errors), median_abs=median(map(abs, errors)),
                min_error=min(errors), max_error=max(errors), max_abs=max(map(abs, errors)),
                outside_30=sum(abs(e) > 30 for e in errors))


def quantile90(inputs):
    return sorted(inputs)[(len(inputs)*9-1)//10]


def spreads(workers):
    result = {}
    for family in ("all", *FAMILIES):
        for metric in ("cpu_ns", "user_ns", "system_ns"):
            groups = [data[metric] for _, _, slot in workers for key, data in slot.items()
                      if family == "all" or key.startswith(family + "-")]
            ranges = [100*Fraction(max(values)-min(values), divisor) for values in groups
                      if (divisor := median(values)) > 0]
            result[family, metric] = dict(
                groups=len(groups), zero_samples=sum(value==0 for values in groups for value in values),
                zero_medians=sum(median(values)==0 for values in groups),
                median_triplet_range_percent=median(ranges), p90_triplet_range_percent=quantile90(ranges),
            )
    return {":".join(key): v for key, v in result.items()}


def collect(studies_dir=BUNDLED_STUDIES, total_export=None):
    attestation = {
        "component-live-clock/evidence/cloud/component_reference.json": COMPONENT_SHA256,
        "standard_reference.json (source of embedded medians)": TOTAL_EXPORT_SHA256,
        "embedded total CPU medians": TOTAL_MEDIANS_SHA256,
    }
    for cohort, digests in INPUTS.items():
        for filename, sha in zip(("http.jsonl.gz (decompressed)", "enrollment.json"), digests, strict=True):
            attestation[f"{STUDIES[cohort]}/{filename}"] = sha
    reference = references(studies_dir / STUDIES["cloud-product-final"], total_export)
    keys = tuple(sorted(reference))
    limits = {k: reference[k]["cpu_ns"] for k in keys}
    cohorts = {c: receipts(studies_dir / STUDIES[c], c, reference) for c in COHORTS}
    scores, pooled = {}, defaultdict(list)
    transfers = []
    full_rates = {}
    for label, workers in cohorts.items():
        outcomes = {}
        cohort_stack = defaultdict(list)
        cohort_rank = defaultdict(list)
        for held in ("full", *FAMILIES):
            training = keys if held == "full" else tuple(k for k in keys if not k.startswith(held + "-"))
            scoring = keys if held == "full" else tuple(k for k in keys if k.startswith(held + "-"))
            assert len(training) == (24 if held == "full" else 18)
            assert len(scoring) == (24 if held == "full" else 6)
            predictions = defaultdict(dict)
            for slot, cpu, raw in workers:
                rates = fit(reference, raw, training)
                if held == "full":
                    full_rates[label, slot] = rates
                for k in scoring:
                    predictions[k][str(slot)] = predict(raw[k], rates)
            observations = {}
            within = {}
            for k in scoring:
                per_slot = {slot: {model: residual(e, limits[k]) for model, e in raw.items()}
                            for slot, raw in predictions[k].items()}
                assert len(per_slot) == 5
                rank2 = {model: sorted(values[model] for values in per_slot.values())[1] for model in MODELS}
                observations[k] = dict(worker_signed_errors_percent=per_slot, rank2_signed_errors_percent=rank2)
                for model in MODELS:
                    individuals = [x[model] for x in per_slot.values()]
                    cohort_stack[held, model].extend(individuals)
                    cohort_rank[held, model].append(rank2[model])
                    grouping = "full" if held == "full" else "leave_family_out"
                    pooled[grouping, "per_worker", model].extend(individuals)
                    pooled[grouping, "rank2", model].append(rank2[model])
            for model in MODELS:
                within[model] = dict(worker=medians(cohort_stack[held,model]), rank2=medians(cohort_rank[held,model]))
            outcomes[held] = dict(controls=observations, summary=within)
        scores[label] = dict(
            cpu_labels=[cpu for _, cpu, _ in workers], fits=outcomes, fixed_probe_triplet_spread=spreads(workers),
            summary={which: {model: {rank: medians([e for h in groups for e in coll[h,model]])
                                    for rank, coll in (("per_worker", cohort_stack), ("rank2", cohort_rank))}
                              for model in MODELS}
                     for which, groups in (("full", ["full"]), ("leave_family_out", list(FAMILIES)))},
        )

    transfer_notes = defaultdict(list)
    for source_index, source in enumerate(COHORTS):
        for dest in COHORTS[source_index+1:]:
            for old_slot, old_label, _ in cohorts[source]:
                for new_slot, new_label, samples in cohorts[dest]:
                    if old_label != new_label:
                        continue
                    pairs = {}
                    prev, fresh = full_rates[source,old_slot], full_rates[dest,new_slot]
                    for title, rates in (("reused", prev), ("refit", fresh)):
                        outcomes = {k: {m: residual(v, limits[k]) for m,v in predict(samples[k], rates).items()} for k in keys}
                        pairs[title] = outcomes
                        for model in MODELS:
                            transfer_notes[title,model].extend(o[model] for o in outcomes.values())
                    transfers.append(dict(source=[source,old_slot], destination=[dest,new_slot], cpu_label=old_label,
                                          signed_errors=pairs,
                                          scale_change_percent={k: residual(fresh[k], prev[k]) for k in ("user_ns","system_ns","cpu_ns")}))
    return dict(files=attestation, policies=list(MODELS), target_observations_used=0, cohorts=scores,
                pooled={":".join(k): medians(v) for k,v in pooled.items()},
                same_cpu_label_forward_transfer=transfers,
                same_cpu_label_summary={":".join(k): medians(v) for k,v in transfer_notes.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--studies-dir", type=Path, default=BUNDLED_STUDIES,
                        help="directory containing the component-live-clock, component-parallel-live and component-repeat-live studies")
    parser.add_argument("--standard-reference", type=Path,
                        help="optionally verify the embedded total CPU medians against the original pinned SDK export")
    args = parser.parse_args()
    print(json.dumps(collect(args.studies_dir, args.standard_reference), default=float,
                     indent=2, sort_keys=True, allow_nan=False))
