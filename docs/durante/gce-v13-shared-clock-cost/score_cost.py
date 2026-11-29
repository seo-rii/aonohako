"""Compare the two clocks on matching eligible requests, counting both executions on a confirmation."""
from collections import Counter, defaultdict

from prepare_cost import HERE, load
from replay_shared import PHASES, evaluate, require

ARMS = ("native", "baseline", "candidate")


def costs(trials):
    totals = {}
    for arm in ARMS:
        rows = [t[arm] for t in trials]
        first = sum(r["first_cpu_ns"] or 0 for r in rows)
        final = sum(r["final_cpu_ns"] for r in rows)
        totals[arm] = dict(first_cpu_ns=first, final_cpu_ns=final, total_cpu_ns=first + final,
                           elapsed_ns=sum(r["elapsed_ns"] for r in rows),
                           routes=dict(Counter(r["route"] for r in rows)))
    retained = sum(t["baseline"]["route"] == t["candidate"]["route"] == "direct" for t in trials)
    return dict(trials=len(trials), arms=totals, baseline_direct=totals["baseline"]["routes"].get("direct", 0),
                retained_baseline_direct=retained)


def gates(cost, thresholds, combined):
    scope = "combined" if combined else "problem"
    baseline, candidate = (cost["arms"][arm] for arm in ("baseline", "candidate"))
    answer = dict(cpu=100 * candidate["total_cpu_ns"] <= thresholds[scope + "_cpu_pct"] * baseline["total_cpu_ns"],
                  matched_retention=(cost["baseline_direct"] > 0 and
                                     100 * cost["retained_baseline_direct"] >=
                                     thresholds[scope + "_retained_pct"] * cost["baseline_direct"]))
    if combined:
        answer["caller_elapsed"] = 100 * candidate["elapsed_ns"] <= thresholds["combined_elapsed_pct"] * baseline["elapsed_ns"]
    return answer


def score(plan, triples):
    protocol = plan["protocol"]
    require(protocol["repetitions"] == 3 and protocol["arms"] == list(ARMS), "different three-arm trial schedule")
    for triple in triples.values():
        require(set(triple) == set(ARMS), "incomplete three-arm public trial")
        for arm, receipt in triple.items():
            first = receipt["first_cpu_ns"]
            require(receipt["route"] in ("native", "direct", "confirmed") and
                    (arm != "native" or receipt["route"] == "native") and
                    type(receipt["final_cpu_ns"]) is int and receipt["final_cpu_ns"] > 0 and
                    type(receipt["elapsed_ns"]) is int and receipt["elapsed_ns"] > 0 and
                    ((type(first) is int and first > 0) if receipt["route"] == "confirmed" else first is None),
                    "inconsistent route, first-attempt cost or final cost")
    accuracy = {}
    for arm in ("baseline", "candidate"):
        pairs = {key: dict(native=triple["native"], candidate=triple[arm]) for key, triple in triples.items()}
        verdicts = evaluate(plan, pairs)
        accuracy[arm] = {key: verdicts[key] for key in ("passes", "cases", "swapped_id_failures")}

    thresholds = protocol["thresholds"]
    require(thresholds == load(HERE / "protocol.json")["thresholds"], "different registered comparison thresholds")
    boots = {}
    for phase in PHASES:
        rows = [(plan["problem_ids"][key[2]], key[-1], triple) for key, triple in triples.items() if key[0] == phase]
        eligible = [(problem, triple) for problem, mode, triple in rows if mode != "swapped-id"]
        by_route = defaultdict(list)
        for _, triple in eligible:
            by_route[triple["baseline"]["route"], triple["candidate"]["route"]].append(triple)
        route_pairs = [dict(baseline_route=b, candidate_route=c, cost=costs(samples))
                       for (b, c), samples in sorted(by_route.items())]
        combined = costs([triple for _, triple in eligible])
        combined_checks = gates(combined, thresholds, True)
        problems = {}
        for problem in sorted(set(plan["problem_ids"].values())):
            data = costs([triple for name, triple in eligible if name == problem])
            problems[problem] = dict(cost=data, checks=gates(data, thresholds, False))
        passes = all(combined_checks.values()) and all(all(p["checks"].values()) for p in problems.values())
        boots[phase] = dict(passes=passes, eligible=combined, checks=combined_checks, problems=problems, route_pairs=route_pairs,
                            with_controls=costs([triple for _, _, triple in rows]),
                            swapped_controls=costs([triple for _, mode, triple in rows if mode == "swapped-id"]))
    return dict(passes=all(r["passes"] for r in [*boots.values(), *accuracy.values()]), thresholds=thresholds,
                accuracy=accuracy, boots=boots)
