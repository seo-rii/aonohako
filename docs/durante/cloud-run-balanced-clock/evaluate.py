"""Check enrollment availability separately from timing accuracy of a disjoint fleet."""
from collections import Counter
import json
from pathlib import Path
from plan import COMMON, HERE, LABELS, SLOTS, encoded, plan, order_for
from replay import checked, read_evidence
from score import checked_samples
from balanced import compare

FREEZE="9d34208652b751e175368f909938b18727a87413"
DIGEST="e3f2b15c7508cfcf12b8e823e11343a012e21d899cf4a13fc8ffaec1fe259af8"


def availability(models):
    counts=Counter(models)
    return all(counts[k]>=2 for k in LABELS)


def evaluate(payload=None):
    reg=json.loads(checked(HERE/"registration.json",DIGEST))
    if payload and reg!=plan(payload):
        raise ValueError("registration differs from rebuilt archive")
    phases=tuple(p for p in SLOTS if (HERE/"evidence"/p).is_dir())
    if len(phases) not in (4,8,12) or phases!=SLOTS[:len(phases)]:
        raise ValueError("invalid wave sequence")
    raw,hosts=read_evidence(HERE,phases,reg,FREEZE,DIGEST)
    models={p:hosts[p]["cpu_model"] for p in phases}
    for n in range(4,len(phases),4):
        if availability(models[p] for p in phases[:n]):
            raise ValueError("enrolled after reaching the frozen stopping condition")
    samples=checked_samples(reg,raw,phases)
    available=availability(models.values())
    if not available and len(phases)<12:
        raise ValueError("required placements still pending")
    results=compare(samples,models,LABELS) if available else None
    return dict(hosts=models,rows=sum(len(r) for _,r in raw.values()),available=available,
                passed=bool(results and results["runs_per_host"]["3"]["passed"]),comparison=results)


if __name__=="__main__":
    import argparse
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload",type=Path)
    cli.add_argument("--write",action="store_true")
    args=cli.parse_args()
    data=encoded(evaluate(args.payload))
    out=HERE/"results.json"
    if args.write:out.write_bytes(data)
    elif out.read_bytes()!=data:raise SystemExit("report differs")
    print("Verified all enrolled Cloud Run placements and the frozen availability and timing gates.")
