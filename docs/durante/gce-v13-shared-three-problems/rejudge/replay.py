"""Account for repeated, byte-identical requests in the published three-problem panel."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from replay_three import verified_panel
from replay_pilot import PHASES, cell_key, require
from pilot_panel import schedule
from score import score


def empty():
    return dict(registered=0, excluded_native=0, first_visits=0, repeat_without_hint=0,
                proposed_hits=0, hits_with_confirmed_route=0, hits_with_direct_route=0, unstable_hits=0,
                candidate_first_cpu_ns=0, candidate_final_cpu_ns=0, independent_native_cpu_ns=0,
                observed_first_cpu_ns_on_confirmed_hits=0, stable_first_cpu_ns_on_confirmed_hits=0,
                candidate_elapsed_ns=0, independent_native_elapsed_ns=0)


def study(streams):
    # Retrospective classification changes the accounting only. Route decisions
    # below depend solely on earlier observed misses in the same boot.
    histories = defaultdict(lambda: (set(), set()))
    for stream in streams.values():
        for digest, eligible, pair in stream:
            if eligible:
                routes, verdicts = histories[digest]
                routes.add(pair["candidate"]["route"])
                verdicts.update(arm["verdict"] for arm in pair.values())
    unstable = {digest: dict(routes=sorted(routes), verdicts=sorted(verdicts))
                for digest, (routes, verdicts) in histories.items() if len(routes) != 1 or len(verdicts) != 1}

    boots = {}
    for phase, stream in streams.items():
        visits = Counter()
        deferred = set()
        by_visit = {i: empty() for i in (1, 2, 3)}
        for digest, eligible, pair in stream:
            visits[digest] += 1
            number = visits[digest]
            require(number in by_visit, "more than three occurrences of one body")
            row = by_visit[number]
            candidate, native = pair["candidate"], pair["native"]
            require(native["route"] == "native", "unexpected instrumented control")
            route = candidate["route"]
            if not eligible:
                require(route == "native", "excluded request reached the clock")
                row["excluded_native"] += 1
                continue
            first = candidate["first_cpu_ns"]
            require((route == "confirmed" and type(first) is int and first > 0) or
                    (route == "direct" and first is None), "unverified first-attempt CPU")
            row["registered"] += 1
            row["candidate_first_cpu_ns"] += first or 0
            row["candidate_final_cpu_ns"] += candidate["final_cpu_ns"]
            row["independent_native_cpu_ns"] += native["final_cpu_ns"]
            row["candidate_elapsed_ns"] += candidate["elapsed_ns"]
            row["independent_native_elapsed_ns"] += native["elapsed_ns"]
            if digest in deferred:
                row["proposed_hits"] += 1
                row["unstable_hits"] += digest in unstable
                if route == "confirmed":
                    row["hits_with_confirmed_route"] += 1
                    row["observed_first_cpu_ns_on_confirmed_hits"] += first
                    if digest not in unstable:
                        row["stable_first_cpu_ns_on_confirmed_hits"] += first
                else:
                    row["hits_with_direct_route"] += 1
            else:
                row["first_visits" if number == 1 else "repeat_without_hint"] += 1
                if route == "confirmed":
                    deferred.add(digest)
        # Cumulative scenarios retain the first N observed visits to each body.
        totals = empty()
        scenarios = []
        for number, row in by_visit.items():
            for k, v in row.items():
                totals[k] += v
            scenarios.append(dict(visits_per_body=number, **totals))
        boots[phase] = dict(by_visit=list(by_visit.values()), scenarios=scenarios)
    return dict(unstable=unstable, boots=boots)


def replay(payload=None):
    plan, reg, pairs, _ = verified_panel(payload)
    verified = score(plan, pairs)
    require(verified["passes"] and verified == json.loads((HERE.parent / "results.json").read_bytes()),
            "different underlying seven-case panel")
    body = reg["request_sha256"]
    require(len(body) == len(set(body.values())) == 60, "ambiguous registered body")
    streams = {}
    for phase in PHASES:
        streams[phase] = [(body[cell_key(cell)], cell[-1] in ("wrong", "correct"), pairs[phase, rep, *cell])
                          for rep, cell, arm in schedule(plan, phase) if arm == "candidate"]
    results = study(streams)
    for digest, diagnostic in results["unstable"].items():
        diagnostic["cell"] = json.loads(next(k for k, v in body.items() if v == digest))
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify", action="store_true")
    cli.add_argument("--payload", type=Path)
    args = cli.parse_args()
    result = replay(args.payload)
    if args.verify:
        require(result == json.loads((HERE / "results.json").read_bytes()), "different rejudge accounting")
        print("Verified the three visit scenarios against 720 HTTP responses and their execution traces.")
    else:
        print(json.dumps(result, indent=2))
