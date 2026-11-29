"""Recalculate the transfer using public native receipts and independent per-ELF probes."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
from fractions import Fraction as F
import json
from pathlib import Path
import re
import runpy
from statistics import median
import tarfile

HERE = Path(__file__).resolve().parent
HTTP = HERE.parent / "gce-v13-edit-envelope"
memory = runpy.run_path(str(HERE.parent / "gce-v13-edit-memory/replay.py"))
paired = memory["paired"]
read, require, sha = paired["read"], paired["require"], paired["sha"]
FREEZE = "c914950e86ba911d5cf2521ddc50047f242cae5b"
REG = "427d5ea898b1d5b5b7cc9fcdefacfe00faaa5c2e99d564305f041d47997806e1"
HTTP_FREEZE = "d3ec17fe28035c964e43fc25d54bf6ea41608369"
HTTP_REG = "4204845892b500333c5dcecd1c4b3d90c2d2b08c278ce64c73762f21f81d30b6"
MODELS = ("raw", "work", "feedback", "word", "memory", "combined")
WORK_KEYS = ("instructions","rep_bytes","rep_entries","rep_movs_bytes","rep_stos_bytes",
             "rep_movs_entries","rep_stos_entries","unsupported_rep_entries")


def verify_registration(probe_payload):
    plan,reg = read(HERE/"frozen.json"), read(HERE/"registration.json")
    public,public_reg = read(HTTP/"plan.json"), read(HTTP/"registration.json")
    require(sha((HERE/"registration.json").read_bytes()) == REG and sha((HERE/"frozen.json").read_bytes()) == reg["payload"]["plan.json"]
            and plan["protocol"] == read(HERE/"protocol.json") and reg["expected_rows"] == {".":60},
            "unregistered diagnostic plan")
    require(sha((HTTP/"registration.json").read_bytes()) == HTTP_REG == plan["public_registration_sha256"] and
            sha((HTTP/"plan.json").read_bytes()) == public_reg["payload"]["plan.json"] and
            plan["protocol"]["source_public"] == public_reg["archive_sha256"] and public_reg["expected_rows"] == {".":416},
            "different public baseline")
    expected = {}
    for size in public["protocol"]["sizes"]:
        data = public["inputs"]["edit-envelope"][str(size)]
        require(data == public["inputs"]["edit-envelope-slow"][str(size)], "different reference input")
        for solver,elf in public["binaries"].items():
            key = f"{size}-{solver}"
            src = "inputs/" + str(size)
            h = sha(data["stdin"].encode())
            require(public_reg["payload"]["bin/"+solver] == reg["payload"]["bin/"+key] == elf
                    and reg["payload"][src] == h, "different executable or input")
            expected[key] = dict(stdin=src,stdin_sha256=h,expected_sha256=sha(data["expected_stdout"].encode()),elf_sha256=elf)
    require(plan["cases"] == expected and len(expected) == 20 and all(reg["payload"][k] == v for k,v in plan["clients"].items()),
            "missing or mismatched external case or client")
    if probe_payload:
        require(sha(probe_payload.read_bytes()) == reg["archive_sha256"], "different probe archive")
        with tarfile.open(probe_payload) as t:
            require({m.name:sha(t.extractfile(m).read()) for m in t} == reg["payload"], "different probe payload")
    return plan,reg,public,public_reg


def probe(phase, host, plan, reg):
    archive = HERE / "evidence" / (phase + ".tar.gz")
    plat,cleanup = host["platform"],host["cleanup"]
    require(host["registration_commit"] == FREEZE and host["archive_sha256"] == reg["archive_sha256"] and host["exit"] == 0
            and host["raw_sha256"] == sha(archive.read_bytes()) and plat["cpu_platform"] == "AMD Milan"
            and plat["machine_type"] == "n2d-standard-4" and plat["threads_per_core"] == 1 and not plat["external_ip"]
            and not plat["service_account"] and plat["disk_auto_delete"] and cleanup["key_removed"]
            and cleanup["instance_http"] == cleanup["boot_disk_http"] == 404 and
            datetime.fromisoformat(host["started_at"]) < datetime.fromisoformat(plat["created_at"]) < datetime.fromisoformat(cleanup["verified_at"]),
            "invalid diagnostic registration, runtime or cleanup")
    with tarfile.open(archive) as t:
        def get(name):
            return t.extractfile("output/" + name).read()
        platform = json.loads(get("platform.json"))
        require(platform["phase"] == phase and platform["cpus"] == [1] and platform["boot_sha256"] == host["boot_sha256"]
                and platform["plan_sha256"] == reg["payload"]["plan.json"], "different guest identity")
        rows = list(map(json.loads, get("trials.jsonl").splitlines()))
        cases = list(plan["cases"])
        seq = [(arm,cases[(rnd+j)%len(cases)]) for rnd,arm in enumerate(plan["protocol"]["rounds"]) for j in range(len(cases))]
        if phase == "repeat":
            seq.reverse()
        require(len(rows) == len(seq) == 60 and len({r["pid"] for r in rows}) == len(rows), "wrong external row count")
        trace = defaultdict(list)
        for cpu,path,pid,old in re.findall(r"\[(\d+)\].*?sched_process_exec: filename=(\S+) pid=(\d+) old_pid=(\d+)",get("exec-trace.txt").decode()):
            if pid == old:
                trace[int(pid)].append((int(cpu),path))
        extra = {m.name for m in t if m.name.startswith("output/reuse-")}
        groups = defaultdict(list)
        ordinary = {}
        for i,(r,(arm,name)) in enumerate(zip(rows,seq,strict=True)):
            pid = r["pid"]
            require((r["index"],r["case"],r["arm"]) == (i,name,arm) and r["exit_code"] == 0
                    and r["stdout_sha256"] == plan["cases"][name]["expected_sha256"]
                    and trace[pid] == [(1,"/var/tmp/durante-pr/dynamorio/"+x) for x in
                                       ("bin64/drrun","lib64/release/libdynamorio.so")], "wrong order, answer or affinity")
            start,end = map(json.loads,get(f"records-{i:03d}/process-{pid}.jsonl").splitlines())
            require(start["pid"] == end["pid"] == pid and start["segment"] == end["segment"] and start["event"] == "start"
                    and start["origin"] == "initial" and end["event"] == "end" and start["cpuid_profile"] == "x86-64-v2"
                    and start["rep_bytes_enabled"] and end["quality"] == "uninterrupted" and end["valid"]
                    and end["threads_started"] == end["threads_finished"] == 1 and end["threads_complete"]
                    and end["signals_observed"] == end["app_exit_code"] == 0 and not end["accounting_error"]
                    and end["app_exit_seen"] and not get(f"probe-{i:03d}.txt"), "incomplete external counter")
            vals = tuple(end[k] for k in WORK_KEYS)
            require(all(type(v) is int and v >= 0 for v in vals) and ordinary.setdefault(name,vals) == vals, "ordinary counter changed")
            if arm == "joint":
                path = f"reuse-{i:03d}.json"
                extra.remove("output/" + path)
                obj = json.loads(get(path))
                h,o = obj["feedback_visits"],obj["other_word_loop_visits"]
                require(obj["pid"] == pid and type(h) is int and type(o) is int and min(h,o) >= 0
                        and h+o <= end["instructions"], "invalid joint counter")
                groups[name].append((h,h+o))
        require(not extra and set(cases) == set(groups) and all(len(v) == 2 and v[0] == v[1] for v in groups.values()),
                "missing or differing diagnostic repeat")
        return {name:dict(feedback=v[0][0],word=v[0][1],external_work=sum(ordinary[name][:2])) for name,v in groups.items()}


def score(r, feature, model, p, b):
    w = r["work"]
    if model in ("memory","combined"):
        if r["memory_kib"] is None:
            return None
        w += b * r["memory_kib"]
    label = "feedback" if model == "combined" else model
    if label in ("feedback","word"):
        if feature is None or feature.get(label) is None:
            return None
        w += p * feature[label]
    return w


def summary_median(values):
    return median(values) if values and all(v is not None for v in values) else None


def status(estimate, limit):
    return "unavailable" if estimate is None else "AC" if estimate <= limit else "TLE"


def evaluate(protocol, public, samples, features):
    p,b = F(protocol["price_per_visit"]),F(protocol["price_per_kib"])
    errors = defaultdict(list)
    counts = {m:dict(cells=Counter(),requests=Counter()) for m in MODELS}
    lost = {m:[] for m in MODELS}
    groups = {}
    prog = public["protocol"]
    role = "edit-envelope"
    for size in prog["sizes"]:
        key = role,size
        ref,*solvers = prog["problems"][role]["solvers"]
        first = samples[key,ref,"before","ample"]
        ref_ns = median(r["native_ns"] for r in first)
        reference = {m:summary_median([score(r,features.get(f"{size}-{ref}"),m,p,b) for r in first]) for m in MODELS[1:]}
        for solver in solvers:
            name = f"{size}-{solver}"
            feat = features.get(name)
            def estimate(r,m):
                if m == "raw":
                    return r["estimate_ns"]
                s = score(r,feat,m,p,b)
                return None if s is None or not reference[m] else F(ref_ns) * s/reference[m]
            ample = samples[key,solver,"alternatives","ample"]
            native = median(r["native_ns"] for r in ample)
            case = dict(native_ns=native, relative_error={}, limits={})
            for m in MODELS:
                v = summary_median([estimate(r,m) for r in ample])
                case["relative_error"][m] = str(v/F(native)-1) if v is not None else None
                if v is not None:
                    errors[m].append(abs(v/F(native)-1))
            for f in prog["factors"]:
                rows = samples[key,solver,"alternatives",f]
                limit = paired["guest"]["deadline"](f,[r["native_ns"] for r in first],prog["ample_ms"])*1_000_000
                actual = ["AC" if r["native_ac"] else "TLE" for r in rows]
                pred = {m:[status(estimate(r,m),limit) for r in rows] for m in MODELS}
                results = {}
                for m,answers in pred.items():
                    for i,(truth,dec) in enumerate(zip(actual,answers,strict=True)):
                        bucket = "unavailable" if dec == "unavailable" else ("correct_" if truth == dec else "false_")+dec
                        counts[m]["requests"][bucket] += 1
                        if truth == pred["work"][i] and dec not in (truth,"unavailable"):
                            lost[m].append([name,f,i])
                    if len(set(actual)) > 1:
                        tag = "issued_on_native_mixed" if any(x != "unavailable" for x in answers) else "native_mixed_unavailable"
                    elif len(set(answers)) > 1:
                        tag = "model_mixed"
                    elif answers[0] == "unavailable":
                        tag = "unavailable"
                    else:
                        tag = ("correct_" if answers[0] == actual[0] else "false_") + answers[0]
                    counts[m]["cells"][tag] += 1
                    results[m] = tag
                case["limits"][f] = dict(limit_ns=limit, native=actual, outcomes=results)
            groups[name] = case
    stats = {m:dict(within=sum(v <= F(1,5) for v in errors[m]), available=len(errors[m]),
                    median_absolute_relative_error=str(median(errors[m])) if errors[m] else None)
             for m in MODELS}
    passed = {m:stats[m]["within"] == len(groups) and median(errors[m]) < median(errors["work"])
              and all(k.startswith("correct_") or k == "native_mixed_unavailable" for k in counts[m]["cells"]) for m in MODELS}
    return dict(groups=groups, errors=stats, counts=counts, lost_baseline_correct_requests=lost, passes=passed)


def replay(probe_payload=None, public_payload=None):
    plan,reg,public,public_reg = verify_registration(probe_payload)
    cloud = read(HERE/"evidence/cloud.json")
    old = read(HTTP/"evidence/infrastructure.json")
    require(set(cloud) == set(old) == {"primary","repeat"} and all(
        len({h[k] for h in [*cloud.values(),*old.values()]}) == 4 for k in ("instance_id","boot_sha256","boot_disk_id")),
        "duplicate or missing guests")
    a,b = [probe(s,cloud[s],plan,reg) for s in ("primary","repeat")]
    require(a == b, "cross-boot probe mismatch")
    binaries = paired["optional_binaries"](public_payload, public_reg, public) if public_payload else None
    boots = {}
    for phase,host in old.items():
        samples,steal = memory["read_samples"](HTTP,phase,host,public,public_reg,HTTP_FREEZE,binaries)
        boots[phase] = dict(**evaluate(plan["protocol"],public,samples,a), steal_ticks=steal)
    return dict(external_features=a, boots=boots, public_http_reused=832, new_public_http=0, new_diagnostic_runs=120)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify",action="store_true")
    parser.add_argument("--probe-payload",type=Path)
    parser.add_argument("--public-payload",type=Path)
    args = parser.parse_args()
    result = replay(args.probe_payload,args.public_payload)
    if args.verify:
        require(result == read(HERE/"results.json"), "stored transfer results differ")
        print("Verified 120 new diagnostic runs, 832 original public HTTP receipts and 224 bounded verdict cells.")
    else:
        print(json.dumps(result,indent=2))
