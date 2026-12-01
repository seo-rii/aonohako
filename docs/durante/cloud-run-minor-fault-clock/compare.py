"""Compare the two registered prices with the same fixed calibration and targets."""
from fractions import Fraction
from statistics import median

from model import FEATURES, fit, fleet, medians


def compare(controls, targets, control_reference, target_reference, workers):
    if len(controls) != 24 or len(targets) != 8 or len(set(controls + targets)) != 32 or len(workers) != 5:
        raise ValueError("expected 24 controls, eight separate targets and five workers")
    if set(control_reference) != set(controls) or set(target_reference) != set(targets):
        raise ValueError("reference keys differ from the registered cases")
    if any(len(samples) != 7 or min(samples) <= 0 for samples in (*control_reference.values(), *target_reference.values())):
        raise ValueError("expected seven positive pinned reference samples")
    control_ns = [median(control_reference[k]) for k in controls]
    worker_vectors = [{key: medians(raw[key]) for key in controls + targets} for raw in workers]

    results = {}
    for name, faults in (("user_system", False), ("user_system_minor_faults", True)):
        prices = []
        for slot, vectors in enumerate(worker_vectors):
            try:
                prices.append(fit([vectors[k] for k in controls], control_ns, price_faults=faults))
            except ValueError as error:
                results[name] = {"unavailable_worker": slot, "reason": str(error)}
                break
        if len(prices) != len(workers):
            continue
        rows = {}
        errors = {}
        for key in targets:
            truth = median(target_reference[key])
            prediction = fleet([vectors[key] for vectors in worker_vectors], prices)
            error = prediction / truth - 1
            rows[key] = dict(reference_ns=truth, estimate_ns=str(prediction), signed_error=str(error),
                             within_30=abs(error) <= Fraction(3, 10))
            errors[key] = abs(error)
        worst = max(targets, key=errors.get)
        results[name] = dict(
            features=list(FEATURES[:len(prices[0].weights)]),
            prices=[dict(scales=list(map(str, price.scales)), coefficients=list(map(str, price.weights)),
                         relative_squared_loss=str(price.loss)) for price in prices],
            rows=rows, within_30=sum(row["within_30"] for row in rows.values()), total=len(rows),
            worst_case=worst, worst_absolute_error=str(errors[worst]))
    return results
