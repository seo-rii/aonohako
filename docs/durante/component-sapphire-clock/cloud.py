"""Freeze all ordinary Cloud predictions before collecting the Intel reference."""

from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent / "component-long-mixed100"
sys.path.insert(0, str(HERE.parent / "component-corpus100"))
import score as common


def measurements():
    expected = "3dcddcf36575c1288fd0fe865b74f50a21ada367fa2e5b75f47b8922a4d5b649"
    folder = STUDY / "evidence/cloud"
    assert sha256((folder / "http.jsonl.xz").read_bytes()).hexdigest() == expected
    meta = {r["case_id"]: r for r in common.read(STUDY / "request-manifest.json")["cases"]}
    pool = common.read(folder / "enrollment.json")
    workers = [w for w in pool if "8481C" in w["install"]["cpu_model"]]
    assert len(workers) == 1 and workers[0]["slot"] == 0
    worker = workers[0]
    samples = defaultdict(list)
    controls = None
    for row in common.lines(folder / "http.jsonl.gz"):
        if row["slot"] != worker["slot"] or row["path"] == "/internal/worker-instance":
            continue
        body = row["response_body"].encode()
        assert row["http_status"] == 200 and common.digest(body) == row["response_sha256"]
        assert row["expected_instance"] == row["response_instance"] == worker["instance"]
        if row["path"] == "/internal/clock-probes":
            response = json.loads(body)
            assert controls is None and response["runtime_profile"] == "standard-v1"
            controls = response["probes"]
        else:
            assert row["path"] == "/execute"
            k = row["phase"]
            assert row["request_sha256"] == meta[k]["request_sha256"] and row["rep"] == len(samples[k])
            audit = common.require_match(common._terminal(BytesIO(body)), meta[k])
            samples[k].append(audit["wait_target_ns"])
    assert len(meta) == 100 and set(samples) == set(meta) and all(len(v) == 3 for v in samples.values())
    assert len(controls) == 24 and all(len(v) == 3 and min(v) > 0 for v in controls.values())
    return dict(slot=worker["slot"], processor=worker["install"]["cpu_model"], instance=worker["instance"],
                observed_target_cpu_ns=samples, boot_cpu_ns=controls, qualified_targets=len(samples))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("verification requires assertions")
    print(json.dumps(measurements(), indent=2, sort_keys=True))
