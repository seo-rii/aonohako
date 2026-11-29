"""Recheck the post-hoc counterexample to a single nonnegative weighted clock at 64 ms."""
import json
import tarfile
from pathlib import Path
from statistics import median

FAST = ("dc-tree", "rebuild")
SLOW = ("dc-braided", "component_scan")
VERDICTS = {FAST: "Accepted", SLOW: "Time Limit Exceeded"}


def verify(folder):
    vectors = {key: [] for key in VERDICTS}
    cpu = {key: [] for key in VERDICTS}
    for boot in ("primary", "repeat"):
        seen = set()
        with tarfile.open(folder / (boot + ".tar.gz")) as archive:
            for row in map(json.loads, archive.extractfile("output/trials.jsonl")):
                graph, solver, ms, mode = row["cell"]
                key = graph, solver
                arm, r = row["arm"], row["result"]
                if key not in VERDICTS:
                    continue
                if (ms, mode, arm) == (64, "correct", "native"):
                    if r["status"] != VERDICTS[key] or row["endpoint"] != "native":
                        raise ValueError("64 ms native controls do not have the required ordering")
                    kind = "native deadline"
                elif (ms, mode) == (4000, "full-clock"):
                    if r["status"] != "Accepted":
                        raise ValueError("missing ample completion")
                    if arm == "native" and row["endpoint"] == "native":
                        cpu[key].append(r["cpu_time_ns"])
                        kind = "native completion"
                    elif arm == "candidate" and row["endpoint"] == "diagnostic":
                        metric = r["work_measurement"]
                        if not metric["complete"]:
                            raise ValueError("incomplete work counters")
                        rep = metric["rep_breakdown"]
                        vectors[key].append((metric["instructions"], rep["movs_bytes"], rep["stos_bytes"]))
                        kind = "measured completion"
                    else:
                        raise ValueError("unexpected ample endpoint")
                else:
                    continue
                identity = key, row["rep"], kind
                if identity in seen:
                    raise ValueError("duplicate witness")
                seen.add(identity)
        expected = {(k, i, kind) for k in VERDICTS for i in range(3)
                    for kind in ("native deadline", "native completion", "measured completion")}
        if seen != expected:
            raise ValueError("missing independent witnesses")

    # A nonnegative price preserves coordinatewise order, even when individual prices are zero.
    # Accepting every fast run would necessarily accept every slow run at the same cutoff.
    fast_minima = tuple(map(min, zip(*vectors[FAST])))
    slow_maxima = tuple(map(max, zip(*vectors[SLOW])))
    if any(fast < slow for fast, slow in zip(fast_minima, slow_maxima)):
        raise ValueError("coordinatewise ordering does not hold across all six repetitions")
    return {"/".join(key): {
        "native_at_64_ms": VERDICTS[key], "native_controls": len(cpu[key]),
        "median_ample_native_cpu_ns": median(cpu[key]),
        "instruction_movs_stos_vectors": sorted(set(vectors[key])),
    } for key in VERDICTS}


if __name__ == "__main__":
    print(json.dumps(verify(Path(__file__).resolve().parent / "evidence"), indent=2))
