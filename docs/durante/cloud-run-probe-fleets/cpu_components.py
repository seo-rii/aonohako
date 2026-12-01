"""A language-independent comparison using separate wait4 user and system CPU prices."""
import argparse
from collections import defaultdict
from fractions import Fraction
import json
from pathlib import Path
from statistics import mean, median

from fleet_score import HERE, FREEZE, REGISTRATION, compare, file_digest, read_workers
from score import journal


def fit(probes, reference, scale):
    """Solve the two-variable regularized least-squares problem on the probes."""
    penalty = Fraction(1, 50)
    xs = [scale * median(u for u,_ in group)/truth for group,truth in zip(probes,reference)]
    ys = [scale * median(s for _,s in group)/truth for group,truth in zip(probes,reference)]
    xx, yy = mean(x*x for x in xs)+penalty, mean(y*y for y in ys)+penalty
    xy = mean(x*y for x,y in zip(xs,ys))
    dx, dy = mean(xs)+penalty, mean(ys)+penalty
    det = xx*yy - xy*xy
    a, b = (dx*yy-dy*xy)/det, (dy*xx-dx*xy)/det
    # A negative unconstrained coefficient puts the optimum on that axis.
    if a < 0:
        a, b = 0, dy/yy
    elif b < 0:
        a, b = dx/xx, 0
    return scale*a, scale*b


def evaluate(root):
    reg = json.loads((HERE/"registration.json").read_bytes())
    if file_digest(HERE/"registration.json") != REGISTRATION:
        raise ValueError("changed registration")
    _, ref, workers, _ = read_workers(root,reg,FREEZE,REGISTRATION,HERE/"guest.py")
    controls = reg["control_keys"]
    targets = [median(ref[k]) for k in controls]
    factors, prices = {}, defaultdict(list)
    for i, times in enumerate(workers[:5]):
        samples = defaultdict(list)
        for line in journal(root/f"h{i}").splitlines():
            r = json.loads(line)
            samples[r["case"]].append((r["user_ns"],r["system_ns"]))
        scale = median(Fraction(truth,median(times[k])) for k,truth in zip(controls,targets))
        a,b = fit([samples[k] for k in controls],targets,scale)
        factors[i] = dict(user=float(a),system=float(b),scalar=float(scale))
        for k in reg["holdout_keys"]:
            prices[k].append(median(a*u+b*s for u,s in samples[k]))
    estimates = {k:median(v) for k,v in prices.items()}
    langs = {c["case"]:c["language"] for c in reg["cases"] if c["case"] in estimates}
    res = compare({"estimates":{"user_system":estimates}},ref,langs)
    return dict(factors=factors,**res)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--evidence",type=Path,default=HERE/"evidence")
    cli.add_argument("--write",action="store_true")
    args=cli.parse_args()
    data=json.dumps(evaluate(args.evidence),indent=2,sort_keys=True)+"\n"
    file=HERE/"cpu-component-results.json"
    if args.write:
        file.write_text(data)
    elif file.read_text()!=data:
        raise SystemExit("different CPU component results")
    print("Verified per-worker user and system CPU prices and all 48 targets.")
