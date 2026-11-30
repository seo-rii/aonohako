"""Verify the shared model's counter-space convex hull from the two original Durante results."""
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
from statistics import median


# Counterclockwise, in the public report's integer units (cycles_x16, operand bytes).
SHARED_HULL = (
    (541680, 388750),
    (668112, 328759),
    (105204476, 18931183),
    (2266704052, 422079023),
    (6140062708, 1551937619),
    (3635155964, 941561915),
    (122143984, 74343923),
    (29412272, 18575874),
    (542676, 389526),
)


def turn(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def shared_interpolation(cycles_x16, operand_bytes):
    point = (cycles_x16, operand_bytes)
    return all(turn(SHARED_HULL[i - 1], vertex, point) >= 0 for i, vertex in enumerate(SHARED_HULL))


def verify_hull(durante):
    here = Path(__file__).resolve().parent
    hashes = json.loads((here / "protocol.json").read_bytes())["fit_sources"]
    points = set()
    for study, digest in zip(("contest_size_clock", "contest_shape_clock"), hashes, strict=True):
        path = durante / "experiments" / study / "results.json"
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"different training results in {path}")
        data = json.loads(raw, parse_float=Fraction)
        cells = data.get("primary", data)["cells"]
        for cell in cells:
            counters = cell["features"]
            point = (16 * median(counters["cycles"]), median(counters["bytes"]))
            if any(int(v) != v for v in point):
                raise ValueError("training median cannot be represented in report units")
            points.add(tuple(map(int, point)))

    # The hull equals the convex polygon if it contains every training point
    # and every vertex is itself a training point.
    for i, b in enumerate(SHARED_HULL):
        a = SHARED_HULL[i - 1]
        if any(turn(a, b, p) <= 0 for p in SHARED_HULL if p != a and p != b):
            raise ValueError("vertices are not strictly convex and counterclockwise")
    if not points.issuperset(SHARED_HULL) or not all(shared_interpolation(*p) for p in points):
        raise ValueError("published hull differs from the training feature pairs")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("durante", type=Path, help="Durante checkout containing the original experiment results")
    verify_hull(cli.parse_args().durante)
    print("Verified the shared calibration hull against both registered training studies.")
