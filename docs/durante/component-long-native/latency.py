"""Compare the SDK caller wall time with an ordinary target HTTP exchange on its own fleet."""

from collections import defaultdict
import json
from pathlib import Path
from statistics import median

from replay import common


def elapsed(folder):
    cloud = folder / "evidence/cloud"
    attempts = defaultdict(list)
    calibration = set()
    for request in common.lines(cloud / "http.jsonl.gz"):
        if request["path"] == "/internal/clock-probes":
            calibration.add(request["phase"])
        if request["path"] == "/execute":
            attempts[request["phase"]].append(request["elapsed_ns"])
    out = {}
    for decision in common.read(cloud / "block-decisions.json"):
        case = decision["case"]
        durations = attempts[case]
        if decision["status"] == "Accepted":
            assert len(durations) == decision["launches"] == 15
        if durations:
            ordinary = median(durations)
            out[case] = dict(caller_ns=decision["elapsed_ns"], includes_calibration=case in calibration,
                             median_ordinary_exchange_ns=ordinary, ordinary_exchanges=len(durations),
                             caller_over_ordinary=decision["elapsed_ns"] / ordinary)
    return out


if __name__ == "__main__":
    print(json.dumps(elapsed(Path(__file__).resolve().parent), indent=2, sort_keys=True))
