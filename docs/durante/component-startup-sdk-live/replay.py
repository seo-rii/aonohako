"""Independently verify all live SDK estimates from raw HTTP responses and paired pinned CPU."""

from collections import defaultdict
from fractions import Fraction
from io import BytesIO
from pathlib import Path
from statistics import median
import json
import sys

HERE = Path(__file__).resolve().parent
FOURTH = HERE.parent / "component-corpus100-startup"
sys.path.insert(0, str(FOURTH))
import score as study

common = study.common


def replay():
    reg = common.read(HERE / "registration.json")
    evidence = HERE / "evidence"
    for name, sha in common.read(evidence / "sha256.json").items():
        assert common.digest((evidence / name).read_bytes()) == sha
    for name, sha in reg["source_sha256"].items():
        assert common.digest((HERE / name).read_bytes()) == sha
    selected = common.read(HERE / "selection.json")
    rows = selected["cases"]
    assert common.digest((FOURTH / "request-manifest.json").read_bytes()) == selected["request_manifest_sha256"]
    full = common.read(FOURTH / "request-manifest.json")["cases"]
    first = {}
    for c in full:
        if c["variant"] == 3:
            first.setdefault(c["language"], c)
    assert rows == list(first.values()) and len(rows) == 6
    meta = {c["case_id"]: c for c in rows}
    order = reg["case_order"]
    assert list(meta) == order
    verification = common.read(evidence / "verified-inputs.json")
    assert verification["registration_sha256"] == common.digest((HERE / "registration.json").read_bytes())
    assert verification["sdk_commit"] == reg["sdk_commit"] and verification["case_order"] == order
    for local, external in (("run.py", "runner_sha256"), ("capture.py", "capture_sha256"), ("common.py", "source_inputs_sha256")):
        assert verification[external] == reg["collector_sources"][local]
    workers = common.read(evidence / "enrollment.json")
    ids = [w["instance"] for w in workers]
    assert len(set(ids)) == len({w["uid"] for w in workers}) == len(workers) == 5
    for i, (w, d) in enumerate(zip(workers, common.read(evidence / "independent-deletion.json"), strict=True)):
        assert w["freeze"] == verification["freeze"] and w["slot"] == d["slot"] == i and w["absent_before"]
        assert w["unauthenticated_status"] in (401, 403)
        assert w["install"]["server_sha256"] == reg["server_sha256"] and w["install"]["runtime_sha256"] == reg["runtime_bundle_sha256"]
        assert w["install"]["panel_sha256"] == reg["calibration_panel_sha256"]
        assert w["settings"] == dict(cpu="1", memory="2Gi", boost=False, gen2=True, concurrency=1, max_instances=1, operator_profile="standard-v1")
        assert d["uid"] == w["uid"] and d["name"] == w["service"] and d["deleted_http"] == 404
        rev, = w["revisions"]
        assert d["revisions"] == [dict(rev, deleted_http=404)]
    medians = common.read(HERE.parents[2] / "python/aonohako/component_reference.json")["medians"]
    rates, probes, paths = {}, {}, defaultdict(list)
    records = defaultdict(lambda: defaultdict(list))
    http_times = defaultdict(list)
    for index, row in enumerate(common.lines(evidence / "http.jsonl.gz"), 1):
        slot, key, route = row["slot"], row["phase"], row["path"]
        assert key in meta and row["ordinal"] == index and row["response_instance"] == ids[slot]
        paths[key, slot].append(route)
        body = row.get("response_body", "").encode()
        assert common.digest(body) == row["response_sha256"]
        if route == "/internal/worker-instance":
            assert row["http_status"] == 204 and row["expected_instance"] is None
            continue
        assert row["expected_instance"] == ids[slot] and row["http_status"] == 200
        if route == "/internal/clock-probes":
            assert key == order[0] and slot not in rates
            control = json.loads(body)
            scales = common._scales(medians, control["probes"], control["component_probes"])
            rates[slot] = (scales.user, scales.system)
            probes[slot] = control["probes"]
            continue
        c = meta[key]
        assert route == "/execute" and row["request_sha256"] == c["request_sha256"]
        assert row["stdin_sha256"] == c["input_sha256"] and row["output_matches_oracle"]
        assert row["elapsed_ns"] > 0
        http_times[key].append(row["elapsed_ns"])
        records[key][slot].append(common.require_match(common._terminal(BytesIO(body)), c))
    gcedir = FOURTH / "evidence/gce"
    refs = defaultdict(list)
    for trial in common.lines(gcedir / "trials.jsonl.gz"):
        name = trial["case"]
        if name in meta:
            assert trial["valid"] and trial["request_sha256"] == meta[name]["request_sha256"]
            refs[name].append(trial["cpu_ns"])
    results = {}
    decisions = common.read(evidence / "block-decisions.json")
    assert [d["case"] for d in decisions] == order
    for k, decision in zip(order, decisions, strict=True):
        assert decision["status"] == "Accepted" and decision["instances"] == ids and decision["restarts"] == 0
        assert decision["launches"] == 15 and decision["within_limit"] and decision["clock"] == reg["clock"]
        assert len(refs[k]) == 7 and all(n > 0 for n in refs[k])
        for slot in range(5):
            before = ["/internal/worker-instance"] + (["/internal/clock-probes"] if k == order[0] else [])
            assert paths[k, slot] == before + ["/execute"] * 3 + ["/internal/worker-instance"]
        estimate = study.price(*study.features(meta[k]["language"], records[k], rates, probes))
        assert Fraction(*decision["reference_cpu_ns"]) == estimate
        reference = median(refs[k]); error = estimate / reference - 1
        results[k] = dict(language=meta[k]["language"], reference_ns=reference, estimate_ns=estimate.as_integer_ratio(),
                          signed_error_pct=float(100 * error), within_30=abs(error) <= Fraction(3, 10),
                          judge_elapsed_ns=decision["elapsed_ns"], individual_http_median_ns=median(http_times[k]))
    return dict(cases=results, passed=sum(v["within_30"] for v in results.values()), total=len(rows))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("replay requires standard Python assertions")
    print(json.dumps(replay(), indent=2, sort_keys=True, allow_nan=False))
