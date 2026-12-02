"""Problem-independent estimate in nanoseconds for a completed five-worker block."""

from fractions import Fraction

WEIGHTS = (362129, 227256, 288198)
OFFSET_NS = 337765


def estimate(raw_medians, adjusted_medians):
    if len(raw_medians) != 5 or len(adjusted_medians) != 5:
        raise ValueError("expected five paired worker medians")
    if any(v <= 0 for v in raw_medians) or any(v < 0 for v in adjusted_medians):
        raise ValueError("invalid worker CPU observations")
    raw = sorted(raw_medians)[1]
    second, third = sorted(adjusted_medians)[1:3]
    return sum(Fraction(w) * x for w, x in zip(WEIGHTS, (raw, second, third), strict=True)) / 1_000_000 + OFFSET_NS
