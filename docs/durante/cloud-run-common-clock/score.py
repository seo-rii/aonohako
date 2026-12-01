"""Validate raw Cloud Run CPU samples and compare two common, uncalibrated clocks."""
from collections import defaultdict
from fractions import Fraction
from itertools import combinations
from statistics import median
from register import PHASES, order_for


def checked_samples(reg, evidence, phases=PHASES):
    samples = defaultdict(dict)
    cases = {c["case"]:c for c in reg["cases"]}
    seen = {field:set() for field in ("instance_uuid","service","revision")}
    runtime_hashes = {}
    if set(evidence) != set(phases):
        raise ValueError("missing or unexpected host")
    for phase in phases:
        identity, rows = evidence[phase]
        for field, values in seen.items():
            value = identity[field]
            if not value or value in values:
                raise ValueError(f"missing or reused {field}")
            values.add(value)
        order = reg["orders"][phase]
        if order != order_for(phase,cases) or len(order) != len(rows):
            raise ValueError("schedule or trial count differs")
        for (name,rep), r in zip(order,rows):
            c = cases[name]
            if (r["case"],r["rep"]) != (name,rep) or any(r[k] != identity[k] for k in seen):
                raise ValueError("restart or trial identity mismatch")
            if r["panel_sha256"] != reg["panel_sha256"] or any(r[k] != c[k] for k in ("program_sha256","input_sha256","stdout_sha256")):
                raise ValueError("wrong binary, case, output or panel")
            exe = r["executable_sha256"]
            if not exe or runtime_hashes.setdefault(name,exe) != exe:
                raise ValueError("runtime changed across trials")
            cpu = r["cpu_ns"]
            if (r["returncode"] != 0 or type(cpu) is not int or cpu <= 0 or
                    any(type(r[k]) is not int or r[k]<0 for k in ("system_ns","user_ns")) or
                    r["system_ns"]+r["user_ns"] != cpu or r["elapsed_ns"] <= 0):
                raise ValueError("invalid completed child timing")
            samples[phase].setdefault(name,[]).append(cpu)
    return samples


def summarize(observations):
    errors = [Fraction(abs(o["ns"]-o["reference_ns"]),o["reference_ns"]) for o in observations]
    worst = max(range(len(errors)),key=errors.__getitem__)
    sides = {}
    for factor in (70,95,105,130):
        sides[str(factor)] = sum((o["ns"]*100 > factor*o["reference_ns"]) != (100>factor) for o in observations)
    inside = sum(e <= Fraction(3,10) for e in errors)
    return dict(total=len(errors),within_30=inside,passed=inside==len(errors),median_error=float(median(errors)),
                worst_error=float(errors[worst]),worst=observations[worst],deadline_disagreements=sides)


def score_quartet(reg, raw, phases):
    categories={c["case"]:c for c in reg["cases"]}
    records=defaultdict(list)
    single_cost=triple_cost=0
    for phase in phases:
        for name, series in raw[phase].items():
            reference=median(median(raw[p][name]) for p in phases if p!=phase)
            def add(method,rep,value):
                records[method].append(dict(host=phase,case=name,rep=rep,ns=value,reference_ns=reference))
            for i,n in enumerate(series):
                add("single",i,n)
            for i in (0,3):
                add("triple",i,median(series[i:i+3]))
                single_cost += series[i]
                triple_cost += sum(series[i:i+3])
            add("host_median",0,median(series))
    def subset(rows,k,groups):
        return {g:summarize([r for r in rows if k(r)==g]) for g in sorted(groups)}
    methods={}
    for method,rows in records.items():
        family=lambda r:categories[r["case"]]["language"]
        methods[method]=dict(overall=summarize(rows),by_host=subset(rows,lambda r:r["host"],phases),
                             by_case=subset(rows,lambda r:r["case"],categories),by_runtime=subset(rows,family,set(map(family,rows))))
    return dict(methods=methods,triple_to_single_child_cpu=triple_cost/single_cost)

def score(reg, evidence):
    raw=checked_samples(reg,evidence)
    quartets=[score_quartet(reg,raw,group) for group in (PHASES[:4],PHASES[4:])]
    observations=[]
    singles=[]
    for group in combinations(PHASES,3):
        other=[p for p in PHASES if p not in group]
        for case in raw[group[0]]:
            ref=median(median(raw[p][case]) for p in other)
            for rep in range(7):
                values=[raw[p][case][rep] for p in group]
                shared=dict(hosts=list(group),case=case,rep=rep,reference_ns=ref)
                observations.append(dict(**shared,ns=median(values)))
                singles.extend(dict(**shared,host=p,ns=n) for p,n in zip(group,values))
    by_case={}
    for name in raw[PHASES[0]]:
        by_case[name]=summarize([r for r in observations if r["case"]==name])
    return dict(quartets=quartets,cross_instance=dict(triple=summarize(observations),single=summarize(singles),
                by_case=by_case,launches_per_submission=3))
