"""Replay the 32-case common fleet clock bounds with standard-library arithmetic."""
from fractions import Fraction
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import replay


def panel():
    """Use the published enrollment and reference checks before taking medians."""
    evidence = replay.HERE / "evidence"
    replay.evaluate(evidence)
    reg = replay.read(replay.HERE / "registration.json")
    cases = {c["case"]: c for c in reg["control_cases"] + reg["targets"]}
    fixed = replay.export_reference(replay.ORIGINAL)
    reference = dict(zip(fixed["control_keys"], map(median, fixed["reference"]), strict=True))
    _, targets, raw_digest = replay.observations(evidence / "gce", "gce", reg, cases)
    if raw_digest != replay.read(evidence / "gce/audit.json")["trials_sha256"]:
        raise ValueError("long reference journal digest differs")
    reference.update({k: median(u + s for u, s in rows) for k, rows in targets.items()})
    total = {k: [] for k in reference}
    components = {k: [] for k in reference}
    for slot in range(reg["workers"]):
        name = f"h{slot}"
        _, samples, _ = replay.observations(evidence / name, name, reg, cases)
        for key, rows in samples.items():
            truth = reference[key]
            total[key].append(Fraction(median(u + s for u, s in rows), truth))
            user, system = zip(*rows)
            components[key].extend((Fraction(median(user), truth), Fraction(median(system), truth)))
    return {"total": total, "components": components}


def verify(matrix, certificate):
    weights = list(map(Fraction, certificate["weights"]))
    optimum = Fraction(certificate["worst_error"])
    width = len(next(iter(matrix.values())))
    if len(weights) != width or min(weights) < 0:
        raise ValueError("invalid nonnegative primal weights")
    errors = [sum(w * x for w, x in zip(weights, row, strict=True)) - 1 for row in matrix.values()]
    if max(map(abs, errors)) != optimum:
        raise ValueError("primal maximum differs from the claimed optimum")

    mass = offset = Fraction(0)
    residual = [Fraction(0)] * width
    for row in certificate["dual"]:
        sign, weight = row["sign"], Fraction(row["weight"])
        if sign not in (-1, 1) or weight <= 0 or row["case"] not in matrix:
            raise ValueError("invalid dual support")
        mass += weight
        offset += sign * weight
        for j, x in enumerate(matrix[row["case"]]):
            residual[j] += sign * weight * x
    if mass != 1 or min(residual) < 0 or -offset != optimum:
        raise ValueError("dual fails to prove the primal optimum")

    pair = certificate["pair"]
    high, low = matrix[pair["high"]], matrix[pair["low"]]
    k = min(a / b for a, b in zip(high, low, strict=True) if b > 0)
    if k != Fraction(pair["minimum_ratio"]) or k <= Fraction(13, 7):
        raise ValueError("pair does not give the claimed 30% contradiction")
    return optimum, (k - 1) / (k + 1)


def main():
    certificates = replay.read(HERE / "certificates.json")
    for name, matrix in panel().items():
        if len(matrix) != 32:
            raise ValueError("expected 32 reference cases")
        optimum, pair = verify(matrix, certificates[name])
        print(f"{name}: 32 cases, optimum {float(optimum):.8%}, two-case bound {float(pair):.8%}")


if __name__ == "__main__":
    main()
