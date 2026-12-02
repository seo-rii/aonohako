"""Verify minimax clock prices with exact rational primal and dual certificates."""

import hashlib
import itertools
import json
from fractions import Fraction
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
FEATURES = ("instructions", "movs_bytes", "stos_bytes", "intercept")
LIMIT = Fraction(3, 10)

# A numerical LP identified tight inequalities. Their names are untrusted hints:
# the reconstruction verifies feasibility on every case and proves optimality.
BASIC = ("convolution-5+", "matching-5+", "convolution-1-")
AFFINE = ("convolution-5+", "matching-5+", "posterize-1+", "mst-5-", "scrivener-5-")
FOLDS = {
    "CPP20": (FEATURES, ("convolution-5+", "matching-1+", "matching-5+", "money-4-", "mst-5-")),
    "RUST2024": (FEATURES, ("matching-1+", "matching-5+", "wall-4+", "mst-5-", "scrivener-5-")),
    "PYPY3": (
        ("instructions", "stos_bytes", "intercept"),
        ("convolution-5+", "posterize-1+", "money-4-", "scrivener-5-"),
    ),
}


def read_verified(relative, expected):
    data = (HERE.parent / relative).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"changed evidence: {relative}")
    return json.loads(data)


def observations():
    runs = read_verified(
        "instrumentation-hundred/results.json",
        "48c8ce9de941a010b974439f85da437b0728ff9bafee2ba98afc4c2a382094b4",
    )
    native = read_verified(
        "component-corpus100/results.json",
        "a97b52dcb6ba054765c0ff1b57968f531143a5de3e8559f9eff7eaf78bb1ab1b",
    )["cases"]
    first, correction = runs["cohorts"]["original"]["cases"], runs["cohorts"]["managed"]["cases"]
    assert set(first) == set(native) and len(first) == 100
    assert all(not row["v13-live"]["qualified"] for row in correction.values())
    rows = {}
    for name, group in first.items():
        row = group["v13-live"]
        if not row["qualified"]:
            continue
        m = row["measurement"]
        assert row["exit_code"] == 0 and row["stdout_matches"] and row["live_matches_final"]
        assert m["quality"] == "uninterrupted" and m["live_progress"] == {k: m[k] for k in FEATURES[:3]}
        r = native[name]
        assert r["language"] == row["language"] and len(r["gce_samples_ns"]) == 7 and r["valid"]
        assert r["gce_ns"] == median(r["gce_samples_ns"]) > 0
        rows[name] = dict(
            language=row["language"],
            features={**m["live_progress"], "intercept": 1},
            cpu=r["gce_ns"],
            low=min(r["gce_samples_ns"]),
            high=max(r["gce_samples_ns"]),
        )
    assert len(rows) == 55
    return rows


def solve(matrix, rhs):
    """Solve the small square basis exactly, rejecting singular hints."""
    n = len(rhs)
    table = [[Fraction(v) for v in [*row, value]] for row, value in zip(matrix, rhs, strict=True)]
    for col in range(n):
        pivot = next(i for i in range(col, n) if table[i][col])
        table[col], table[pivot] = table[pivot], table[col]
        divisor = table[col][col]
        table[col] = [v / divisor for v in table[col]]
        for i in range(n):
            if i != col:
                scale = table[i][col]
                table[i] = [v - scale * u for v, u in zip(table[i], table[col], strict=True)]
    return [row[-1] for row in table]


def scaled(row, feature, sign, use_range):
    y = row["cpu"] if not use_range else row["high" if sign == 1 else "low"]
    return Fraction(sign * row["features"][feature], y)


def fraction(value):
    return [value.numerator, value.denominator]


def predict(row, prices):
    return sum(row["features"][key] * price for key, price in prices.items())


def certificate(rows, allowed, nonzero, hints, use_range=False):
    active = [(hint[:-1], 1 if hint[-1] == "+" else -1) for hint in hints]
    assert len(active) == len(nonzero) + 1 and len(set(active)) == len(active)
    basis = [[scaled(rows[name], f, sign, use_range) for f in nonzero] for name, sign in active]
    signs = [sign for _, sign in active]

    # Solve active equations sign * (predicted / observed - 1) == error.
    variables = solve([[*row, -1] for row in basis], signs)
    prices = {f: Fraction(0) for f in allowed}
    prices.update(zip(nonzero, variables[:-1], strict=True))
    error = variables[-1]
    assert error >= 0 and all(v >= 0 for v in prices.values())
    for row in rows.values():
        low, high = (row["low"], row["high"]) if use_range else (row["cpu"], row["cpu"])
        assert (1 - error) * low <= predict(row, prices) <= (1 + error) * high

    # Multiplying those inequalities by the nonnegative dual weights proves
    # every admissible price vector has error >= -sum(weight * sign).
    dual = solve([*zip(*basis, strict=True), [1] * len(active)], [0] * len(nonzero) + [1])
    assert min(dual) >= 0 and sum(dual) == 1
    for f in allowed:
        assert (
            sum(
                w * scaled(rows[name], f, sign, use_range)
                for w, (name, sign) in zip(dual, active, strict=True)
            )
            >= 0
        )
    assert -sum(w * sign for w, sign in zip(dual, signs, strict=True)) == error
    report = dict(
        count=len(rows),
        worst_fraction=fraction(error),
        worst_pct=float(100 * error),
        prices_ns={k: fraction(v) for k, v in prices.items()},
        active_weights={k: fraction(v) for k, v in zip(hints, dual, strict=True)},
    )
    return prices, report


def pair_bound(rows):
    best = Fraction(0)
    witness = {}
    for numerator, denominator in itertools.permutations(rows, 2):
        a, b = rows[numerator], rows[denominator]
        if any(a["features"][f] and not b["features"][f] for f in FEATURES):
            continue
        bound = max(Fraction(a["features"][f], b["features"][f]) for f in FEATURES if b["features"][f])
        ratio = Fraction(a["cpu"], b["cpu"])
        error = (ratio - bound) / (ratio + bound)
        if error > best:
            best = error
            witness = dict(
                numerator=numerator,
                denominator=denominator,
                counter_maximum=fraction(bound),
                reference_ratio=fraction(ratio),
                lower_bound_pct=float(100 * error),
            )
    return witness


def replay():
    rows = observations()
    models = {}
    for name, allowed, nonzero, hints in (
        ("proportional", FEATURES[:3], ("instructions", "stos_bytes"), BASIC),
        ("affine", FEATURES, FEATURES, AFFINE),
    ):
        models[name] = {
            mode: certificate(rows, allowed, nonzero, hints, use_range=(mode == "range"))[1]
            for mode in ("median", "range")
        }
    folds = {}
    for family, (nonzero, hints) in FOLDS.items():
        train = {k: r for k, r in rows.items() if r["language"] != family}
        test = {k: r for k, r in rows.items() if r["language"] == family}
        prices, fit = certificate(train, FEATURES, nonzero, hints)
        errors = {k: predict(r, prices) / r["cpu"] - 1 for k, r in test.items()}
        worst = max(errors, key=lambda k: abs(errors[k]))
        folds[family] = dict(
            training=fit,
            test_count=len(errors),
            passed=sum(abs(v) <= LIMIT for v in errors.values()),
            worst=worst,
            worst_signed_pct=float(100 * errors[worst]),
            signed_error={k: fraction(v) for k, v in errors.items()},
        )
    return dict(
        completed=len(rows),
        missing=100 - len(rows),
        models=models,
        held_out_runtime=folds,
        pair=pair_bound(rows),
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("The certificate verifier requires Python assertions.")
    print(json.dumps(replay(), sort_keys=True, indent=2))
