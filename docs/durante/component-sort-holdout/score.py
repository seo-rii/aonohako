"""Replay the public v2 decision and the same-receipt v1 comparator."""
from fractions import Fraction
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from statistics import median

import packet


HERE = Path(__file__).resolve().parent
FREEZE = "b02efd3af06912099803b9ce8ae14ea4b88bd1b2"
REGISTRATION_SHA256 = "0caa0ac9b917da95c24c3215bd6858cefb719e419d10d4a60a7db00ef3519312"


def replay():
    registration = (HERE / "registration.json").read_bytes()
    if sha256(registration).hexdigest() != REGISTRATION_SHA256:
        raise ValueError("changed prospective sorting registration")
    reg = json.loads(registration)
    ratio = Fraction(*reg["factor"]) / Fraction(*reg["v1_factor"])
    if reg["clock"] != "component-target-v2" or ratio != Fraction(39, 40):
        raise ValueError("changed global clock price")

    spec = importlib.util.spec_from_file_location("managed_clock_replay", HERE.parent / "component-heap-holdout/score.py")
    audit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(audit)
    result = audit.replay(HERE, FREEZE, packet, len(packet.CASES))
    previous_errors = []
    for row in result["cases"].values():
        previous = Fraction(*row["estimated_ns"]) / ratio
        error = 100 * (previous / row["reference_ns"] - 1)
        row["v1_estimated_ns"] = previous.as_integer_ratio()
        row["v1_signed_error_pct"] = float(error)
        row["v1_within_30"] = abs(error) <= 30
        previous_errors.append(abs(error))
    result["v1_within_30"] = sum(error <= 30 for error in previous_errors)
    result["v1_median_absolute_pct"] = float(median(previous_errors))
    result["v1_worst_absolute_pct"] = float(max(previous_errors))
    return result


if __name__ == "__main__":
    print(json.dumps(replay(), sort_keys=True, indent=2, allow_nan=False))
