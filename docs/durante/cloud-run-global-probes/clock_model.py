"""Calibrate a fleet once and report a common native CPU estimate in nanoseconds."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "python"))
from aonohako.clock_model import Calibration, SELECTIONS, calibrate, estimate, selected_workers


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
