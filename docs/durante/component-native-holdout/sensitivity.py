"""Exact feasibility of a single post-multiplier on the observed comparisons."""
from fractions import Fraction
import json
from pathlib import Path


def managed_ratios(studies):
    baseline = json.loads((studies / "component-target-baseline/results.json").read_bytes())
    heap = json.loads((studies / "component-heap-holdout/results.json").read_bytes())
    groups = dict(baseline["archived"], fresh=baseline["fresh"])
    previous = {
        f"managed/{group}/{case}": Fraction(*row["ratio"])
        for group, models in groups.items() for case, row in models["target_scaled"]["cases"].items()
    }
    previous.update({f"managed/heap/{case}": Fraction(*row["estimated_ns"]) / row["reference_ns"]
                     for case, row in heap["cases"].items()})
    if len(previous) != 96:
        raise ValueError("expected all 96 prior comparisons")
    return previous


def feasible(ratios):
    if not ratios or any(value <= 0 for value in ratios.values()):
        raise ValueError("timing ratios must be positive")
    smallest = min(ratios, key=ratios.get)
    largest = max(ratios, key=ratios.get)
    low = Fraction(7, 10) / ratios[smallest]
    high = Fraction(13, 10) / ratios[largest]
    optimum = 2 / (ratios[smallest] + ratios[largest])
    worst = optimum * ratios[largest] - 1
    return dict(count=len(ratios), feasible=low <= high, low_witness=smallest, high_witness=largest,
                minimum_allowed=low.as_integer_ratio(), maximum_allowed=high.as_integer_ratio(),
                best_possible_worst_absolute_pct=float(100 * worst))
