"""Calibrate a fleet once and report a common native CPU estimate in nanoseconds."""
import argparse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
import json
from pathlib import Path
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


def calibrate(reference: Sequence[Sequence[int]],
              workers: Sequence[Sequence[Sequence[int]]], *, selection: str = "ranked") -> list[Calibration]:
    """Calibrate every supplied slot from the same 24 ordered probes."""
    _check_fleet_size(len(workers), selection)
    if len(reference) != 24:
        raise ValueError("expected 24 reference probes")
    targets = [_time_median(samples, 7) for samples in reference]
    profiles = []
    for slot, probes in enumerate(workers):
        if len(probes) != len(targets):
            raise ValueError(f"worker {slot} did not complete every calibration probe")
        times = [_time_median(samples, 3) for samples in probes]
        ratios = [Fraction(target, time) for target, time in zip(targets, times)]
        scale = median(ratios)
        residuals = sorted(max(scale / ratio, ratio / scale) for ratio in ratios)
        # For 24 probes the median absolute log error orders workers exactly as
        # the product of the two central symmetric ratios.
        profiles.append(Calibration(slot, scale, residuals[11] * residuals[12]))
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


def _ratio(value):
    if (not isinstance(value, list) or len(value) != 2
            or any(type(n) is not int or n <= 0 for n in value)):
        raise ValueError("expected a positive numerator and denominator")
    return Fraction(*value)


def _read(path):
    return json.loads(path.read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    calibration = commands.add_parser("calibrate", help="calibrate slots from verified probe times")
    calibration.add_argument("probes", type=Path, help='JSON with "reference" [24][7] and "workers" [slots][24][3]')
    calibration.add_argument("--selection", choices=SELECTIONS, default="ranked",
                             help="ranked uses 12 slots, enrolled accepts 5 or 12")
    inference = commands.add_parser("estimate", help="price a completed workload from verified CPU times")
    inference.add_argument("profile", type=Path, help="JSON printed by calibrate")
    inference.add_argument("samples", type=Path, help='JSON object mapping enrollment slots, e.g. "0", to three CPU times')
    inference.add_argument("--count", type=int, choices=(3, 5, 12), default=5)
    inference.add_argument("--selection", choices=SELECTIONS, default="ranked",
                           help="select by probe fit (default) or by enrollment order")
    args = parser.parse_args()
    try:
        if args.command == "calibrate":
            data = _read(args.probes)
            profiles = calibrate(data["reference"], data["workers"], selection=args.selection)
            result = {"schema": 1, "workers": [
                {"slot": w.slot, "scale": w.scale.as_integer_ratio(), "dispersion": w.dispersion.as_integer_ratio()}
                for w in profiles]}
        else:
            data = _read(args.profile)
            if data["schema"] != 1:
                raise ValueError("unknown calibration schema")
            profiles = [Calibration(row["slot"], _ratio(row["scale"]), _ratio(row["dispersion"]))
                        for row in data["workers"]]
            groups = _read(args.samples)
            slots = {str(slot) for slot in range(len(profiles))}
            if not isinstance(groups, dict) or not groups.keys() <= slots:
                raise ValueError("expected samples by numeric enrollment slot")
            time = estimate(profiles, {int(key): values for key, values in groups.items()}, args.count,
                            selection=args.selection)
            result = {"cpu_ns": (2*time.numerator + time.denominator) // (2*time.denominator),
                      "exact_ns": time.as_integer_ratio(), "worker_count": args.count}
        print(json.dumps(result, sort_keys=True))
    except (KeyError, TypeError, ValueError, OSError) as err:
        parser.exit(2, f"invalid clock input: {err}\n")


if __name__ == "__main__":
    main()
