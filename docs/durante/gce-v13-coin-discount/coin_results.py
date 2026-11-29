"""Aggregate direct coin verdicts, conditional native results and paired CPU costs."""
from collections import Counter, defaultdict
from fractions import Fraction

from receipt_checks import require


def arm_results(rows, arm):
    routes, stops, native_counts = Counter(), Counter(), Counter()
    cpu = fallback_cpu = native_cpu = direct_wrong = fallback_wrong = 0
    cells = defaultdict(list)
    disagreements = []
    for row in rows:
        calls = row["requests"]
        native, meter = (calls[k]["receipt"] for k in ("native",arm))
        for record in calls.values():
            response = record["receipt"]
            require(response.get("cpu_time_sampling") is None and response.get("cpu_time_normalization") is None and
                    response["status"] in ("Accepted","Time Limit Exceeded"), "different native accounting or outcome")
        route = row["routes"][arm]
        routes[route] += 1
        stops[meter["work_measurement_execution"]["termination_source"]] += 1
        native_counts[native["status"]] += 1
        cpu += meter["cpu_time_ns"]
        native_cpu += native["cpu_time_ns"]
        final = meter
        if route == "fallback":
            final = calls[arm+"_fallback"]["receipt"]
            fallback_cpu += final["cpu_time_ns"]
        if final["status"] != native["status"]:
            direct_wrong += route != "fallback"
            fallback_wrong += route == "fallback"
            disagreements.append(dict(cell=row["cell"],route=route,native=native["status"],native_ns=native["cpu_time_ns"],
                                      final=final["status"],final_ns=final["cpu_time_ns"]))
        cells[tuple(row["cell"][1:])].append((route,native["status"]))
    mixed = [g for g in cells.values() if len({n for _,n in g})>1]
    return dict(routes=routes,stops=stops,native=native_counts,direct_wrong=direct_wrong,
                fallback_disagreements=fallback_wrong,disagreements=disagreements,
                mixed_native_cells=len(mixed),direct_on_mixed_cells=sum(any(r!="fallback" for r,_ in g) for g in mixed),
                clock_cpu_ns=cpu,fallback_cpu_ns=fallback_cpu,total_cpu_ns=cpu+fallback_cpu,
                native_comparison_cpu_ns=native_cpu,over_native=str(Fraction(cpu+fallback_cpu,native_cpu)))
