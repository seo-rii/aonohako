"""Calibrate a fleet once and report a common native CPU estimate in nanoseconds."""
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from statistics import median


SELECTIONS = ("ranked", "enrolled")


@dataclass(frozen=True)
class Calibration:
    slot: int
    scale: Fraction
    dispersion: Fraction


def _time_median(samples, repeats):
    if (not isinstance(samples, Sequence) or len(samples) != repeats
            or any(type(time_ns) is not int or time_ns <= 0 for time_ns in samples)):
        raise ValueError(f"expected {repeats} positive integer CPU times in nanoseconds")
    # All enrolled reference and worker batches have an odd number of samples.
    return median(samples)


def _check_fleet_size(size: int, selection: str) -> None:
    if selection not in SELECTIONS:
        raise ValueError(f"unknown worker selection {selection!r}")
    if size != 12 and not (size == 5 and selection == "enrolled"):
        raise ValueError("expected 12 worker slots, or 5 with enrolled selection")


def reference_medians(reference: Sequence[Sequence[int]]) -> tuple[int, ...]:
    if len(reference) != 24:
        raise ValueError("expected 24 reference probes")
    return tuple(_time_median(samples, 7) for samples in reference)


def calibrate_slot(slot: int, targets: Sequence[int], probes: Sequence[Sequence[int]]) -> Calibration:
    """Fit one price for a worker from the 24 fixed reference medians."""
    if len(targets) != 24 or len(probes) != len(targets):
        raise ValueError(f"worker {slot} did not complete every calibration probe")
    times = [_time_median(samples, 3) for samples in probes]
    ratios = [Fraction(target, time) for target, time in zip(targets, times)]
    scale = median(ratios)
    residuals = sorted(max(scale / ratio, ratio / scale) for ratio in ratios)
    # For 24 probes the median absolute log error orders workers exactly as
    # the product of the two central symmetric ratios.
    return Calibration(slot, scale, residuals[11] * residuals[12])


def calibrate(reference: Sequence[Sequence[int]],
              workers: Sequence[Sequence[Sequence[int]]], *, selection: str = "ranked") -> list[Calibration]:
    """Calibrate every supplied slot from the same 24 ordered probes."""
    _check_fleet_size(len(workers), selection)
    targets = reference_medians(reference)
    profiles = [calibrate_slot(slot, targets, probes) for slot, probes in enumerate(workers)]
    return selected_workers(profiles, len(profiles), selection=selection)


def selected_workers(calibrated: Sequence[Calibration], count: int = 5, *,
                     selection: str = "ranked") -> list[Calibration]:
    """Select workers using only the enrolled probe profile."""
    if type(count) is not int or count not in (3, 5, 12):
        raise ValueError("supported worker counts are 3, 5 and 12")
    _check_fleet_size(len(calibrated), selection)
    if count > len(calibrated) or {w.slot for w in calibrated} != set(range(len(calibrated))):
        raise ValueError("profile must cover all selected slots with distinct consecutive enrollment IDs")
    if any(type(w.slot) is not int or not isinstance(w.scale, Fraction) or not isinstance(w.dispersion, Fraction)
           or w.scale <= 0 or w.dispersion < 1 for w in calibrated):
        raise ValueError("invalid worker profile")
    if selection == "enrolled":
        return sorted(calibrated, key=lambda worker: worker.slot)[:count]
    return sorted(calibrated, key=lambda worker: (worker.dispersion, worker.slot))[:count]


def estimate(calibrated: Sequence[Calibration], observations: Mapping[int, Sequence[int]],
             count: int = 5, *, selection: str = "ranked") -> Fraction:
    """Use three independent completed launches from each selected worker."""
    selected = selected_workers(calibrated, count, selection=selection)
    if not isinstance(observations, Mapping) or any(type(slot) is not int or not 0 <= slot < len(calibrated) for slot in observations):
        raise ValueError("unknown worker slot in observations")
    if any(worker.slot not in observations for worker in selected):
        raise ValueError("missing observations for a selected worker")
    times = {slot: _time_median(samples, 3) for slot, samples in observations.items()}
    return median([worker.scale * times[worker.slot] for worker in selected])
