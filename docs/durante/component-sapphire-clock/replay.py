"""Replay the matched-worker, single-price CPU clocks against a separate Intel reference."""

from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
from io import BytesIO
import json
from statistics import median

from cloud import HERE, STUDY, common, measurements

LIMIT = Fraction(3, 10)
FREEZE = "a3575fd35f026181096017b87680c0807ab5d97e"


def paired_reference(reg, cases, folder):
    hashes = common.read(folder / "sha256.json")
    assert {"identity.json", "platform.json", "independent-deletion.json", "controls.json",
            "trials.jsonl.gz", "raw-sse.jsonl.gz"} <= hashes.keys()
    for name, digest in hashes.items():
        assert sha256((folder / name).read_bytes()).hexdigest() == digest
    identity, platform, deleted = (common.read(folder / (s + ".json"))
                                   for s in ("identity", "platform", "independent-deletion"))
    registration_sha256 = common.digest((HERE / "registration.json").read_bytes())
    assert identity["freeze"] == platform["source"] == FREEZE
    assert identity["registration_sha256"] == platform["registration_sha256"] == registration_sha256
    artifact_fields = ("server_sha256", "runtime_bundle_sha256", "request_manifest_sha256")
    assert all(identity[k] == reg[k] for k in artifact_fields)
    assert identity["guest_sha256"] == reg["guest_sources"]["gce_guest.py"]
    assert platform["cpu_platform"] == reg["gce_platform"] and platform["machine_type"] == reg["gce_machine_type"]
    assert platform["threads_per_core"] == 1 and platform["oci_source_manifest_sha256"] == reg["image"].split("@sha256:")[1]
    assert deleted["results"] == {"instances":404, "disks":404} and deleted["private_key_removed"]
    assert all(deleted[k] == platform[k] for k in ("name", "instance_id", "disk_id"))
    kernel, worker = identity["kernel"], identity["worker"]
    assert kernel["affinity"] == worker["affinity"] == [1] and kernel["cpu1_thread_siblings"] == "1"
    assert len(kernel["models"]) == 1 and reg["gce_model_contains"] in kernel["models"][0]
    controls = common.read(folder / "controls.json")
    assert controls["slot"] == 0 and controls["http_status"] == 200
    assert controls["content_type"].split(";", 1)[0] == "application/json"
    assert controls["worker_nonce"] == controls["worker"]["worker_nonce"] == identity["control_nonce"]
    assert controls["worker_nonce"] != worker["worker_nonce"] and controls["control_pid"] != identity["target_pid"]
    assert controls["worker"]["affinity"] == [1] and controls["confirmed_exit"] is not None
    binding_fields = (*artifact_fields, "freeze", "registration_sha256", "boot_id")
    assert all(controls[k] == identity[k] for k in binding_fields)
    assert controls["panel_sha256"] == reg["calibration_panel_sha256"]
    assert controls["response_sha256"] == common.digest(controls["response_body"].encode())
    control_data = json.loads(controls["response_body"])
    assert control_data["runtime_profile"] == "standard-v1"
    assert control_data["probes"].keys() == control_data["component_probes"].keys()
    for k, samples in control_data["probes"].items():
        assert len(samples) == 3 and min(samples) > 0 and all(t == parts["user_ns"]+parts["system_ns"]
            for t, parts in zip(samples, control_data["component_probes"][k], strict=True))
    repeats = reg["gce_repeats"]
    assert repeats == 7 and len(cases) == 100
    planned = [(rep,k) for rep in range(1,repeats+1) for k in sorted(cases, key=lambda k: sha256(
        f'{reg["gce_order"]}/{rep}/{k}'.encode()).digest())]
    assert sha256(''.join(f'{rep}/{k}\n' for rep,k in planned).encode()).hexdigest() == reg["rounds_sha256"]
    out = defaultdict(list)
    for ordinal, ((rep,k), row, frame) in enumerate(zip(planned, common.lines(folder/"trials.jsonl.gz"),
                                                        common.lines(folder/"raw-sse.jsonl.gz"), strict=True), 1):
        assert (row["case"], row["rep"], row["ordinal"]) == (k,rep,ordinal)
        assert row["boot_id"] == kernel["boot_id"] and row["worker_nonce"] == worker["worker_nonce"]
        assert all(row[field] == identity[field] for field in binding_fields)
        assert row["mode"] == "ordinary"
        assert row["artifacts"] == cases[k]["artifact_digests"]
        for field in ("request_sha256", "input_sha256", "expected_sha256"):
            assert row[field] == cases[k][field]
        data = frame["response_body"].encode()
        assert frame["ordinal"] == ordinal and len(data) == row["sse_bytes"]
        assert sha256(data).hexdigest() == row["sse_sha256"]
        if row["valid"]:
            audit = common.require_match(common._terminal(BytesIO(data)), cases[k])
            assert row["accounting"] == audit and row["cpu_ns"] == audit["wait_target_ns"]
            out[k].append(row["cpu_ns"])
        else:
            out[k].append(None)
    assert out.keys() == cases.keys() and all(len(v) == repeats for v in out.values())
    return control_data["probes"], out


def compare(prices, labels, cases):
    scores = {}
    for k, estimates in prices.items():
        times = labels[k]
        if any(t is None for t in times):
            continue
        error = Fraction(estimates, median(times))-1
        scores[k] = dict(estimate_ns=estimates.as_integer_ratio(), reference_ns=median(times),
                         signed_pct=float(100*error), passed=abs(error)<=LIMIT,
                         compatible_with_reference_range=Fraction(7,10)*min(times)<=estimates<=Fraction(13,10)*max(times))
    groups = {}
    for group in ["all", *sorted({r["language"] for r in cases.values()})]:
        enrolled = [k for k in cases if group == "all" or cases[k]["language"] == group]
        usable = [k for k in enrolled if k in scores]
        worst = max(usable, key=lambda k:abs(scores[k]["signed_pct"]),default=None)
        groups[group] = dict(enrolled=len(enrolled), measured=len(usable),passed=sum(scores[k]["passed"] for k in usable),
                             worst=worst,worst_signed_pct=scores[worst]["signed_pct"] if worst else None)
    return dict(groups=groups, cases=scores)


def replay():
    raw = measurements()
    reg = common.read(HERE/"registration.json")
    assert raw == common.read(HERE/"cloud.json") and reg["cloud_sha256"] == common.digest((HERE/"cloud.json").read_bytes())
    assert reg["protocol_sha256"] == common.digest((HERE/"protocol.md").read_bytes())
    source = STUDY/"request-manifest.json"
    assert reg["request_manifest_sha256"] == common.digest(source.read_bytes())
    cases = {r["case_id"]:r for r in common.read(source)["cases"]}
    controls, intel = paired_reference(reg,cases,HERE/"evidence")
    assert set(controls) == set(raw["boot_cpu_ns"]) and len(controls) == 24
    ratios = {k:Fraction(median(v),median(raw["boot_cpu_ns"][k])) for k,v in controls.items()}
    scale = median(ratios.values())
    ordinary = {k:median(v) for k,v in raw["observed_target_cpu_ns"].items()}
    first = {k:v[0] for k,v in raw["observed_target_cpu_ns"].items()}
    milan = {k:v["gce_samples_ns"] for k,v in common.read(STUDY/"results.json")["cases"].items()}
    result = dict(boot_scale=scale.as_integer_ratio(), boot_ratios={k:r.as_integer_ratio() for k,r in ratios.items()},
                  raw_intel=compare(ordinary,intel,cases), scaled_intel=compare({k:v*scale for k,v in ordinary.items()},intel,cases),
                  first_intel=compare(first,intel,cases), raw_milan=compare(ordinary,milan,cases))
    # The extreme price/reference ratios prove the best possible fixed scale in hindsight.
    speeds = {k:Fraction(t,median(intel[k])) for k,t in ordinary.items() if all(intel[k])}
    if speeds:
        lo,hi = min(speeds,key=speeds.get),max(speeds,key=speeds.get)
        a,b = speeds[lo],speeds[hi]
        result["fixed_scale_capacity"] = dict(complete=len(speeds), low_case=lo, high_case=hi,
             best_scale=(2/(a+b)).as_integer_ratio(), minimum_worst_pct=float(100*(b-a)/(a+b)))
    return result


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("verification requires assertions")
    print(json.dumps(replay(), indent=2, sort_keys=True))
