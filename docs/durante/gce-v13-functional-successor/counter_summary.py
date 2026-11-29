"""Summarize complete work and in-flight prefixes independently for the new problem."""
from collections import defaultdict
import json
from statistics import median
import tarfile

from prepare_successor import HERE, load


def counters():
    keys = load(HERE / "protocol.json")["keys"]
    groups = defaultdict(list)
    for boot in ("primary", "repeat"):
        with tarfile.open(HERE / "evidence" / (boot + ".tar.gz")) as archive:
            for row in map(json.loads, archive.extractfile("output/trials.jsonl")):
                key, solver, ms, mode = row["cell"]
                if key not in keys or mode != "correct" or row["arm"] != "candidate":
                    continue
                result = row["result"]
                if "work_measurement" in result:
                    report = result["work_measurement"]
                    kind = "complete"
                    value = dict(instructions=report["instructions"], **{k: report["rep_breakdown"][k]
                                 for k in ("movs_bytes", "stos_bytes")})
                else:
                    kind = "crossing_prefix"
                    value = result["work_measurement_confirmation"]["clock"]["progress"]
                groups[key, solver, ms, kind].append(value)
    return [dict(input=key, solver=solver, limit_ms=ms, observation=kind, trials=len(values),
                 median_instruction_plus_rep=median(sum(v[k] for k in ("instructions", "movs_bytes", "stos_bytes"))
                                                   for v in values),
                 ranges={k: [min(x[k] for x in values), max(x[k] for x in values)]
                         for k in ("instructions", "movs_bytes", "stos_bytes")})
            for (key, solver, ms, kind), values in sorted(groups.items())]
