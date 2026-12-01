"""Compare disjoint fleets with equal hardware composition and one shared rule."""
from itertools import product
from statistics import median
from score import summarize


def compare(samples, models, labels):
    groups=[[p for p in sorted(samples) if models[p]==label] for label in labels]
    if len(groups)!=3 or any(len(g)<2 for g in groups):
        raise ValueError("two distinct placements of each declared CPU cohort are required")
    allocations=list(product(*groups))
    pairs=[(a,b) for a in allocations for b in allocations if set(a).isdisjoint(b)]
    out={}
    for size in (1,3,7):
        observations=[]
        for measured,heldout in pairs:
            for case in samples[measured[0]]:
                ref=median(median(samples[h][case]) for h in heldout)
                for start in range(0,8-size,size):
                    ns=median(median(samples[h][case][start:start+size]) for h in measured)
                    observations.append(dict(servers=measured,controls=heldout,case=case,rep=start,ns=ns,reference_ns=ref))
        out[str(size)]=summarize(observations)
    return dict(cohorts=labels,eligible_instances=sum(map(len,groups)),disjoint_ordered_pairs=len(pairs),runs_per_host=out)


if __name__=="__main__":
    import json
    from pathlib import Path
    from register import PHASES
    from score import checked_samples
    root=Path(__file__).resolve().parent
    evidence={p:(json.loads((root/"evidence"/p/"identity.json").read_bytes()),
                 list(map(json.loads,(root/"evidence"/p/"trials.jsonl").read_bytes().splitlines()))) for p in PHASES}
    models={p:evidence[p][0]["cpu_model"] for p in PHASES}
    labels=sorted(m for m in set(models.values()) if list(models.values()).count(m)>=2)
    print(json.dumps(compare(checked_samples(json.loads((root/"registration.json").read_bytes()),evidence),models,labels),indent=2))
