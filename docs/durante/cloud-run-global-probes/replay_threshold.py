"""Replay sequential votes on completed GCE and Cloud Run study measurements."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
from statistics import median

from clock_model import calibrate, estimate
from evaluate import HERE, read_all
from threshold_vote import BoundResult, decide


def replay(root):
    reg, reference, workers, _ = read_all(root)
    controls = reg["control_keys"]
    profile = calibrate([reference[k] for k in controls], [[w[k] for k in controls] for w in workers])
    cases = reg["holdout_keys"]
    out = {}
    for percent in (70, 95, 105, 130):
        rows = {}
        for case in cases:
            truth_ns = median(reference[case])
            limit = Fraction(percent * truth_ns, 100)
            times = {slot: w[case] for slot, w in enumerate(workers)}
            crossings = 0

            def observed(request):
                nonlocal crossings
                cpu_ns = times[request.slot][request.repetition]
                guard_ns = request.raw_limit_ms * 1_000_000
                if cpu_ns > guard_ns:
                    # A cutoff could reach this branch before the full recorded
                    # run finishes. Use the smallest strict crossing as a
                    # witness. No measured kill time or overshoot is available.
                    crossings += 1
                    observed_ns = guard_ns + 1
                    result = dict(status="Time Limit Exceeded", verdict_source="cpu_time",
                                  reason="cpu time limit exceeded")
                else:
                    observed_ns = cpu_ns
                    result = dict(status="Accepted", verdict_source="stdout", exit_code=0)
                result.update(cpu_time_ns=observed_ns, cpu_accounting=dict(selected_source="wait_rusage",
                                                                           wait_target_ns=observed_ns))
                return BoundResult(request, result)

            decision = decide(profile, limit, observed)
            if decision.within_limit != (estimate(profile, times) <= limit):
                raise ValueError(f"sequential vote changed the full-clock comparison for {case}")
            rows[case] = dict(launches=decision.launches, completed_samples_above_raw_cutoff=crossings,
                              within_limit=decision.within_limit, agrees_with_reference=decision.within_limit == (truth_ns <= limit))
        out[str(percent)] = dict(cases=rows, sequential_launches=sum(r["launches"] for r in rows.values()),
                                 full_launches=15 * len(rows), comparisons=len(rows),
                                 within_limit=sum(r["within_limit"] for r in rows.values()),
                                 reference_disagreements=sum(not r["agrees_with_reference"] for r in rows.values()),
                                 completed_samples_above_raw_cutoff=sum(r["completed_samples_above_raw_cutoff"] for r in rows.values()))
    return dict(reference="fresh-pinned-gce", policy="five-best-individual-probe-fits",
                selected_slots=[w.slot for w in profile[:5]], by_percent_of_reference=out)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--evidence", type=Path, default=HERE / "evidence")
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    data = json.dumps(replay(args.evidence), indent=2, sort_keys=True) + "\n"
    path = HERE / "quorum-results.json"
    if args.write:
        path.write_text(data)
    elif path.read_text() != data:
        raise SystemExit("reported threshold replay differs")
    print("Verified sequential decisions against the 15-launch fleet clock for all 144 comparisons.")
