"""Train exact nonnegative prices on controls and predict from worker features."""
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
from statistics import median

FEATURES = ("user_ns", "system_ns", "minor_faults")


def exact_median(values):
    return Fraction(median([Fraction(value) for value in values]))


def medians(launches):
    if len(launches) != 3:
        raise ValueError("expected three Cloud Run launches")
    return tuple(exact_median(r[k] for r in launches) for k in FEATURES)


def linear_system(matrix, target):
    """Return the exact unique solution, or None for a dependent subset."""
    rows = [list(row) + [value] for row, value in zip(matrix, target, strict=True)]
    n = len(rows)
    for col in range(n):
        pivot = next((i for i in range(col, n) if rows[i][col]), None)
        if pivot is None:
            return None
        rows[col], rows[pivot] = rows[pivot], rows[col]
        scale = rows[col][col]
        rows[col] = [x / scale for x in rows[col]]
        for i in range(n):
            if i != col and rows[i][col]:
                factor = rows[i][col]
                rows[i] = [a - factor * b for a, b in zip(rows[i], rows[col], strict=True)]
    return [row[-1] for row in rows]


@dataclass(frozen=True)
class Prices:
    scales: tuple
    weights: tuple
    loss: Fraction

    def predict(self, features):
        terms = (w * x / scale for w, x, scale in
                 zip(self.weights, features[:len(self.weights)], self.scales, strict=True) if scale)
        return sum(terms, Fraction(0))


def fit(controls, reference, *, price_faults):
    if len(controls) != 24 or len(reference) != 24 or any(y <= 0 for y in reference):
        raise ValueError("expected 24 positive control references")
    n = 3 if price_faults else 2
    if any(len(row) != len(FEATURES) or min(row) < 0 for row in controls):
        raise ValueError("invalid control features")
    scales = tuple(exact_median(row[j] for row in controls) for j in range(n))
    if any(scale == 0 and any(row[j] for row in controls) for j, scale in enumerate(scales)):
        raise ValueError("nonzero control feature has a zero median")
    columns = [j for j in range(n) if scales[j]]
    rows = [[Fraction(row[j], y) / scale if scale else Fraction(0) for j, scale in enumerate(scales)]
            for row, y in zip(controls, reference, strict=True)]
    best = None
    for size in range(len(columns) + 1):
        for subset in combinations(columns, size):
            gram = [[sum(row[i] * row[j] for row in rows) for j in subset] for i in subset]
            target = [sum(row[i] for row in rows) for i in subset]
            candidate = linear_system(gram, target)
            if candidate is None or any(w < 0 for w in candidate):
                continue
            weights = [Fraction(0)] * n
            for j, w in zip(subset, candidate, strict=True):
                weights[j] = w
            loss = sum((sum(a * b for a, b in zip(row, weights)) - 1) ** 2 for row in rows)
            active = tuple(j for j, w in enumerate(weights) if w > 0)
            key = (loss, len(active), active)
            if best is None or key < best[0]:
                best = (key, tuple(weights))
    return Prices(scales, best[1], best[0][0])


def fleet(medians_by_worker, prices):
    if len(prices) != 5 or len(medians_by_worker) != 5:
        raise ValueError("expected five enrolled worker predictions")
    predictions = [p.predict(x) for x, p in zip(medians_by_worker, prices, strict=True)]
    return sorted(predictions)[1]
