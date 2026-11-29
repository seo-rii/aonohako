"""Register an ample-only graph price interval and a new prospective graph."""
import argparse
from collections import defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "gce-v13-paths-cutoffs"
sys.path.insert(0, str(SOURCE))
import cutoffs

original = cutoffs.original
read, require, sha = cutoffs.read, cutoffs.require, cutoffs.sha
from verify_durante_native_boundaries import model_binding


def fit(samples, old_low, old_high):
    lower, upper, spread = Fraction(old_low), Fraction(old_high), Fraction(1)
    for native, work in samples.values():
        if len(native) != 6 or len(work) != 6 or min(native + work) <= 0:
            raise ValueError("expected six positive independent measurements per group")
        lower = min(lower, Fraction(min(native), max(work)))
        upper = max(upper, Fraction(max(native), min(work)))
        spread = max(spread, Fraction(max(native), min(native)))
    scale = 1_000_000
    return (Fraction(lower*scale//spread, scale), Fraction(-(-upper*spread*scale//1), scale), spread)


def derive():
    parent, reg, _ = original["registered"]()
    previous = original["replay"]()
    proto = read(HERE / "protocol.json")
    samples = defaultdict(lambda: ([], []))
    for host in previous.values():
        for row in host["ample_intervals"]:
            native, work = samples[row["size"], row["solver"]]
            native.extend(row["native_ns"])
            work.extend(row["work"])
    require(len(samples) == 8, "unexpected source calibration cells")
    low, high, spread = fit(samples, parent["lower"], parent["upper"])
    options = read(HERE.parent / "gce-v13-judge-transfer/evidence/primary/v13/counter-probe.json")["rows"][0][
        "receipt"]["work_measurement_execution"]["time_estimate"]["runtime_options_id"]
    policy = dict(parent["policy"], model_id="paths-ample-margin", reference_id="paths-live-ample-both-boots",
                  instruction_ns_numerator=low.numerator, rep_byte_ns_numerator=low.numerator, ns_denominator=low.denominator)
    require(model_binding(parent["policy"], options) == parent["binding"], "different runtime options")
    plan = {k: parent[k] for k in ("runtime", "controller", "binaries")}
    plan.update(protocol=proto, inputs={}, lower=str(low), upper=str(high), native_spread=str(spread),
                policy=policy, binding=model_binding(policy, options))
    for target in proto["centers"]:
        size, ms = target["size"], target["limit_ms"]
        plan["inputs"][size] = dict(parent["inputs"][size], limits_ms=[ms-1, ms, ms+1, proto["ample_ms"]])
    live = original["prepare"]
    args = proto["new_graph"]
    n = args[0]
    require(str(n) not in plan["inputs"], "expected a prospective graph")
    fresh = live.inputs(dict(proto, inputs=[args]), Fraction(parent["reference_ns_per_vertex"]))[str(n)]
    limits = set(fresh["limits_ms"])
    a, b = sorted(map(int, parent["inputs"]))
    for target in proto["centers"]:
        solver = target["solver"]
        med_a, med_b = (median(Fraction(t) for t in samples[str(v),solver][0]) for v in (a,b))
        estimate = med_a + (med_b-med_a)*Fraction(n-a,b-a)
        center = round(estimate/1_000_000)
        limits.update([center-1, center, center+1])
    fresh["limits_ms"] = sorted(limits)
    require(min(limits) > 0 and max(limits) == proto["ample_ms"], "invalid graph deadlines")
    plan["inputs"][str(n)] = fresh
    return plan, reg


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original_overlay", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    plan, parent = derive()
    cutoffs.write_registered_guest(args.original_overlay, args.destination, plan, parent, HERE)
