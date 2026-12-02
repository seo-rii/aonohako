"""Recompute the two product-side journals and compare exact CPU estimates."""
from collections import defaultdict
import gzip
import json
from pathlib import Path
from statistics import median

import cloud_replay
import packet
import score


HERE = Path(__file__).resolve().parent


def native_receipts(reg):
    root = HERE / "evidence/gce"
    identity = score.read(root / "identity.json")
    audit = score.read(root / "audit.json")
    platform = score.read(root / "platform.json")
    deletion = score.read(root / "independent-deletion.json")
    compilation = score.read(HERE / "evidence/cloud/compiled.json")
    score.require(deletion["results"] == audit["cleanup"] == {"instances": 404, "disks": 404}
                  and deletion["instance_id"] == platform["instance_id"]
                  and deletion["disk_id"] == platform["disk_id"] and deletion["private_key_removed"],
                  "pinned worker cleanup not independently verified")
    score.require(platform["source"] == reg["compiler_freeze"] == identity["freeze"] == audit["freeze"]
                  and platform["registration_sha256"] == reg["compiler_registration_sha256"] == audit["registration_sha256"]
                  and platform["oci_source_manifest_sha256"] == reg["image"].split("@sha256:")[1]
                  and platform["cpu_platform"] == "AMD Milan" and platform["threads_per_core"] == 1
                  and identity["kernel"]["affinity"] == [1] and identity["kernel"]["cpu1_thread_siblings"] == "1",
                  "pinned worker enrollment differs")
    raw = gzip.decompress((root / "trials.jsonl.gz").read_bytes())
    score.require(packet.digest(raw) == audit["receipts_sha256"]["trials.jsonl"]
                  and audit["artifacts_sha256"] == compilation["artifacts_sha256"]
                  and audit["compile_instance"] == compilation["instance"], "reference input or journal differs")
    rows = [json.loads(line) for line in raw.splitlines()]
    order = [(rep, name) for rep in range(1, 8) for name in reg["case_order"]]
    score.require(len(rows) == len(order) == 224, "incomplete native execution")
    observations = defaultdict(list)
    for ordinal, ((rep, name), row) in enumerate(zip(order, rows, strict=True), 1):
        expected = reg["cases"][name]
        score.require((row["ordinal"], row["rep"], row["case"], row["mode"]) == (ordinal, rep, name, "ordinary")
                      and row["freeze"] == identity["freeze"] and row["worker_nonce"] == audit["worker_nonce"]
                      and row["server_sha256"] == reg["server_sha256"]
                      and row["artifacts"] == compilation["cases"][name]["files"]
                      and row["stdout_sha256"] == expected["expected_sha256"] and row["exit_code"] == 0
                      and row["status"] == "Accepted" and row["verdict_source"] == "stdout",
                      f"reference identity or output differs for {name}")
        accounting = row["accounting"]
        fields = ("wait_user_ns", "wait_system_ns", "rusage_baseline_ns")
        cpu = row["cpu_ns"]
        score.require(type(cpu) is int and cpu > 0 and accounting["selected_source"] == "wait_rusage"
                      and all(type(accounting[k]) is int and accounting[k] >= 0 for k in fields)
                      and accounting["wait_target_ns"] == cpu == sum(accounting[k] for k in fields[:2]) - accounting[fields[2]],
                      "invalid CPU counters")
        observations[name].append(cpu)
    score.require(all(median(times) == audit["medians"][name]["cpu_ns"] for name, times in observations.items()),
                  "independent pinned medians differ")
    return audit


def replay():
    reg = score.read(HERE / "registration.json")
    plan = score.read(HERE / "evidence/cloud/confirmed-freeze.json")
    tested = cloud_replay.replay()
    score.require(tested["complete"] == 32 and tested["diagnostics"] ==
                  ["Wrong Answer", "Time Limit Exceeded", "Unavailable"], "unexpected live verdict outcomes")
    native = native_receipts(reg)
    rows = score.read(HERE / "evidence/cloud/decisions.json")
    return dict(freeze=plan["commit"], cloud_http_rows=tested["http_rows"], native_rows=native["rows"],
                diagnostics=tested["diagnostics"], **score.evaluate(reg, rows, native))


if __name__ == "__main__":
    print(json.dumps(replay(), sort_keys=True, indent=2, allow_nan=False))
