"""Compare the matched Cloud Run submissions with a separate seven-round Milan reference."""
import argparse
from collections import defaultdict
from fractions import Fraction
import json
from pathlib import Path
from statistics import median

from score_milan import HERE, MODEL, QUORUM, digest, originals, read, replay, require


def evaluate():
    folder = HERE / "reference"
    reg = read(folder / "registration.json")
    identity = read(folder / "identity.json")
    host = read(folder / "platform.json")
    gone = read(folder / "cleanup.json")
    protocol = read(HERE / "evidence/protocol.json")
    cpu = read(QUORUM.parent / "cloud-run-probe-fleets/evidence/gce/identity.json")
    registered = digest((folder / "registration.json").read_bytes())
    require(registered == identity["registration_sha256"] == "38613dc2241a415dc1f6e36d8e249eebceafc28d43a17afb569311ed7bb1a76c"
            and digest((folder / "guest.py").read_bytes()) == reg["guest_sha256"]
            and digest((QUORUM.parent / "cloud-run-native-cutoffs/guest.py").read_bytes()) == reg["native_guest_sha256"]
            and digest((json.dumps(protocol, sort_keys=True) + "\n").encode()) == reg["source_protocol_sha256"]
            and reg["image"] == identity["image"] == protocol["image"]
            and reg["image"].endswith("@sha256:" + host["verified_oci_manifest_sha256"])
            and reg["server_sha256"] == identity["server_sha256"] == protocol["files"]["server"]["sha256"],
            "different registration, image or native worker")
    require(identity["cpu_affinity"] == [reg["cpu"]] == [1] and identity["thread_siblings_list"] == "1"
            and identity["cpu_model"] == MODEL and identity["boot_id"] != cpu["revision"]
            and host["cpu_platform"] == "AMD Milan" and host["threads_per_core"] == reg["threads_per_core"] == 1
            and host["machine_type"] == reg["machine_type"] == "n2d-standard-4" and host["zone"] == reg["zone"]
            and not host["external_ip"] and not host["service_account"] and host["disk_auto_delete"]
            and gone == dict(name=host["name"], disk=host["disk_id"], instance=host["instance_id"],
                             boot_disk_http=404, instance_http=404), "reference placement differs")
    for command, key in (("python3", "cpython"), ("pypy3", "pypy")):
        require(identity["interpreter"][command]["sha256"] == cpu["runtime_sha256"][key], "different interpreter")
    cases = originals()
    samples = defaultdict(dict)
    journal = map(json.loads, (folder / "trials.jsonl").read_bytes().splitlines())
    for index, ((case, rep), record) in enumerate(zip(reg["schedule"], journal, strict=True), 1):
        source = cases[case]
        require(reg["cases"][case] == dict(body_sha256=source["body_sha256"], input_sha256=source["input_sha256"],
                    program_sha256=source["program_sha256"], solver_stdout_sha256=digest(source["solver_stdout"].encode()))
                and (record["case"], record["rep"], record["ordinal"], record["body_sha256"])
                == (case, rep, index, source["body_sha256"]), "unexpected native run or request bytes")
        native = record["native"]
        require(native["status"] == ("Accepted" if source["correct"] else "Wrong Answer")
                and native["exit_code"] == 0 and native["verdict_source"] == "stdout"
                and native.get("stdout", source["solver_stdout"]) == source["solver_stdout"]
                and native["cpu_accounting"]["selected_source"] == "wait_rusage"
                and type(native["cpu_time_ns"]) is int and native["cpu_time_ns"] == native["cpu_accounting"]["wait_target_ns"] > 0
                and rep not in samples[case], "unverified native completion")
        samples[case][rep] = native["cpu_time_ns"]
    require(samples.keys() == cases.keys() and all(set(s) == set(range(7)) for s in samples.values()),
            "incomplete independent reference")
    observed = {r["case"]: r for r in read(HERE / "evidence/outcome.json")["cases"]}
    rows = {}
    for item in replay()["cases"]:
        key = item["case"]
        truth = median(samples[key].values())
        estimate = Fraction(*item["estimate_ns"])
        error = estimate / truth - 1
        raw_error = Fraction(median(observed[key]["native_ns"]), truth) - 1
        rows[key] = dict(gce_ns=truth, estimate_ns=estimate.as_integer_ratio(), error=float(error),
                         raw_error=float(raw_error), within_30=abs(error) <= Fraction(3, 10))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = evaluate()
    raw = json.dumps(result, indent=2, sort_keys=True) + "\n"
    path = HERE / "fresh-reference-results.json"
    if args.write:
        path.write_text(raw)
    elif raw != path.read_text():
        raise SystemExit("saved reference comparison differs")
    print(f"Verified 49 pinned launches and {sum(row['within_30'] for row in result.values())}/7 estimates within 30%.")
