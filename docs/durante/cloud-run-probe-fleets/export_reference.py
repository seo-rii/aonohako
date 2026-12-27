"""Export the fixed Milan reference, optionally joined with a new fleet's boot probes."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import zlib

ORIGINAL = Path(__file__).resolve().parent.parent / "cloud-run-global-probes"
# Verify the registry-neutral archive. Preserve the original exported identifiers
# below because they are part of the SDK and worker protocol.
PUBLISHED_RECEIPT = "bb1f1c74595e6b6509e12a0cc60043090740112d6b5b070a22a619dd013fe038"
PUBLISHED_REGISTRATION = "decc9f06ba580586af162f509b36ed9f9f76454a051901253f6915beffe97324"
RECEIPT_SHA256 = "fd87eaf22fbce91c981632728e6120ee9d940ee65030b273379840b1819b3a95"


def verify(data, digest, name):
    if sha256(data).hexdigest() != digest:
        raise ValueError(f"unexpected {name} digest")
    return data


def export_reference(study):
    gce = study / "evidence" / "gce"
    receipt = json.loads(verify((gce / "cloud.json").read_bytes(), RECEIPT_SHA256, "Milan receipt"))
    registration = json.loads(verify((study / "registration.json").read_bytes(),
                                     receipt["registration_sha256"], "registration"))
    identity = json.loads(verify((gce / "identity.json").read_bytes(), receipt["identity_sha256"], "identity"))
    raw = gzip.decompress((gce / "trials.jsonl.gz").read_bytes())
    verify(raw, receipt["journal_sha256"], "execution journal")
    if (receipt["cpu_platform"] != "AMD Milan" or receipt["threads_per_core"] != 1
            or identity["affinity"] != [receipt["pinned_cpu"]] or identity["revision"] != receipt["boot_id"]):
        raise ValueError("unverified pinned reference")

    keys = registration["control_keys"]
    cases = {case["case"]: case for case in registration["cases"]}
    schedule = registration["orders"]["gce"]
    count = 7 * len(keys)
    probes = schedule[:count]
    if (len(set(keys)) != len(keys) or len(keys) != 24
            or Counter(map(tuple, probes)) != Counter(product(keys, range(7)))):
        raise ValueError("expected seven registered reference runs for each of the 24 controls")

    samples = {key: [None] * 7 for key in keys}
    for ordinal, (line, (key, rep)) in enumerate(zip(raw.splitlines()[:count], probes, strict=True), 1):
        row = json.loads(line)
        case = cases[key]
        if ((row["case"], row["rep"], row["ordinal"]) != (key, rep, ordinal)
                or any(row[field] != value for field, value in identity.items())
                or any(row[field] != case[field] for field in ("program_sha256", "input_sha256", "stdout_sha256"))
                or row["executable_sha256"] != identity["runtime_sha256"][case["language"]]
                or row["returncode"] != 0 or row["accounting"] != "linux_wait4_child_user_plus_system_us"
                or row["cpu_ns"] <= 0 or row["cpu_ns"] != row["user_ns"] + row["system_ns"]):
            raise ValueError(f"inconsistent reference probe {key} repetition {rep}")
        samples[key][rep] = row["cpu_ns"]
    return {
        "control_keys": keys,
        "reference": [samples[key] for key in keys],
        "source": {
            "boot_id": receipt["boot_id"],
            "receipt_sha256": PUBLISHED_RECEIPT,
            "registration_sha256": PUBLISHED_REGISTRATION,
            "journal_sha256": receipt["journal_sha256"],
        },
    }


def ordered_workers(path, keys):
    slots = json.loads(path.read_bytes())
    if not isinstance(slots, list) or len(slots) not in (5, 12):
        raise ValueError("expected the first 5 or all 12 worker slots in enrollment order")
    ordered = []
    for slot, probes in enumerate(slots):
        if not isinstance(probes, dict) or set(probes) != set(keys):
            raise ValueError(f"worker {slot} must contain exactly the 24 registered probe IDs")
        groups = [probes[key] for key in keys]
        for key, group in zip(keys, groups):
            if (not isinstance(group, list) or len(group) != 3
                    or any(type(ns) is not int or ns <= 0 for ns in group)):
                raise ValueError(f"expected three positive integer CPU times for worker {slot}, probe {key}")
        ordered.append(groups)
    return ordered


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--study", type=Path, default=ORIGINAL, help="directory containing the original registration and evidence")
    cli.add_argument("--workers", type=Path,
                     help="JSON array of the first 5 or all 12 slots in enrollment order; each maps probe IDs to three CPU times in nanoseconds")
    args = cli.parse_args()
    try:
        result = export_reference(args.study)
        if args.workers is not None:
            result["workers"] = ordered_workers(args.workers, result["control_keys"])
        print(json.dumps(result, allow_nan=False))
    except (OSError, EOFError, ValueError, TypeError, KeyError, zlib.error) as exc:
        cli.exit(2, f"invalid probe input: {exc}\n")


if __name__ == "__main__":
    main()
