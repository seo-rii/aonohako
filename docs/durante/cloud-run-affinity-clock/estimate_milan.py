"""Estimate pinned Milan CPU nanoseconds from three trusted native Cloud Run receipts."""
import argparse
import json
from pathlib import Path
import re
from statistics import median

MODEL = "AMD EPYC 7B13"
NUMERATOR = 183855269
DENOMINATOR = 261566250
DIGEST = re.compile("[0-9a-f]{64}")


def estimate(rows):
    if len(rows) != 3:
        raise ValueError("three native executions on one matching worker are required")
    identity = ("instance_uuid", "service", "revision", "executable_sha256", "program_sha256",
                "input_sha256", "stdout_sha256", "guest_sha256", "panel_sha256")
    first = rows[0]
    for field in identity:
        value = first.get(field)
        if not isinstance(value, str) or not value or any(r.get(field) != value for r in rows):
            raise ValueError(f"missing or inconsistent {field}")
        if field.endswith("_sha256") and not DIGEST.fullmatch(value):
            raise ValueError(f"invalid {field}")
    for tag in ("ordinal", "rep"):
        values = [r.get(tag) for r in rows]
        if any(type(v) is not int or v < int(tag == "ordinal") for v in values) or len(set(values)) != 3:
            raise ValueError("requires distinct run receipts")
    for r in rows:
        if (r.get("cpu_model") != MODEL or r.get("mode", "default") != "default"
                or r.get("accounting") != "linux_wait4_child_user_plus_system_us"
                or type(r.get("returncode")) is not int or r["returncode"] != 0
                or any(type(r.get(k)) is not int or r[k] < 0 for k in ("cpu_ns", "user_ns", "system_ns"))
                or not r["cpu_ns"] or r["cpu_ns"] != r["user_ns"] + r["system_ns"]):
            raise ValueError("requires successful default-affinity CPU receipts on the registered model")
        if "launch_affinity" in r and r["launch_affinity"] != r.get("affinity"):
            raise ValueError("worker did not use its default launch mask")
    native = median(r["cpu_ns"] for r in rows)
    rounded = (native * NUMERATOR + DENOMINATOR // 2) // DENOMINATOR
    return dict(cpu_ns=rounded, native_median_ns=native, launches=3, cpu_model=MODEL,
                scale_numerator=NUMERATOR, scale_denominator=DENOMINATOR)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("journal", type=Path, help="three JSONL receipts for the same completed submission and input")
    args = cli.parse_args()
    try:
        rows = [json.loads(line) for line in args.journal.read_bytes().splitlines()]
        print(json.dumps(estimate(rows), sort_keys=True))
    except (KeyError, TypeError, ValueError, OSError) as exc:
        cli.exit(2, f"no common estimate: {exc}\n")
