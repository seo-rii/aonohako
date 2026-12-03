"""Test sensitivity to the seven ordinary GCE reference observations for each frozen estimate."""

from fractions import Fraction
import json
from pathlib import Path


def comparison(price, references):
    estimate = Fraction(*price)
    low, high = min(references), max(references)
    passing = sum(abs(estimate / t - 1) <= Fraction(3, 10) for t in references)
    return dict(passing_trials=passing, trials=len(references),
                min_signed_error_pct=float(100 * (estimate / high - 1)),
                max_signed_error_pct=float(100 * (estimate / low - 1)),
                outside_even_at_best_reference=(estimate > Fraction(13, 10) * high
                                                or estimate < Fraction(7, 10) * low))


def summarize(results):
    methods = ("startup", "sustained")
    out = {}
    for name, row in results["cases"].items():
        samples = row["gce_samples_ns"]
        case = {}
        if row["valid_reference"]:
            assert len(samples) == 7 and all(type(t) is int and t > 0 for t in samples)
            case["gce_range_over_median_pct"] = 100 * (max(samples) - min(samples)) / row["gce_median_ns"]
            for method, price in zip(methods, (row, row["sustained"]), strict=True):
                if "estimate_ns" in price:
                    case[method] = comparison(price["estimate_ns"], samples)
        out[name] = case
    totals = {method: dict(all_seven_in_band=sum(v[method]["passing_trials"] == 7 for v in out.values() if method in v),
                           median_misses_outside_full_reference_range=sum(
                               not (row if method == "startup" else row["sustained"])["within_30"]
                               and out[name].get(method, {}).get("outside_even_at_best_reference", False)
                               for name, row in results["cases"].items()))
              for method in methods}
    return dict(cases=out, counts=totals)


if __name__ == "__main__":
    folder = Path(__file__).resolve().parent
    print(json.dumps(summarize(json.loads((folder / "results.json").read_bytes())), sort_keys=True, indent=2))
