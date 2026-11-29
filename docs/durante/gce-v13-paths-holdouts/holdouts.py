"""Register two previously unseen shortest-path queues against the fixed Milan prices."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import tarfile
import tempfile

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "gce-v13-paths-margin"
sys.path.insert(0, str(SOURCE))
from margin import cutoffs, read, require, sha

SOURCE_REG = "50f100c14b0f74204df15164f7db344e1aff0f51939e8bedd12e8885eaa4812d"
SOURCE_RAW = "d7c6164e01dde359bf5670af958107dc6177e6a953dffa7e5607020bd5fadd5a"


def reference(parent, proto):
    path = SOURCE / "evidence/primary.tar.gz"
    require(sha(path.read_bytes()) == SOURCE_RAW, "different ample reference data")
    size = str(proto["reference_vertices"])
    with tarfile.open(path) as archive:
        rows = [row for row in map(json.loads, archive.extractfile("output/trials.jsonl"))
                if row["cell"][1] == size and row["cell"][3] == parent["protocol"]["ample_ms"]]
    result = {}
    for solver in proto["reference_solvers"]:
        group = [row for row in rows if row["cell"][2] == solver]
        require(len(group) == 3 and all(row["route"] == "accepted" and
                row["requests"]["native"]["receipt"]["status"] == "Accepted" for row in group), "bad ample references")
        work = [row["requests"]["clock"]["receipt"]["work_measurement"] for row in group]
        require(all(r["complete"] and r["quality"] == "uninterrupted" for r in work), "incomplete reference clock")
        result[solver] = dict(native_ns=median(row["requests"]["native"]["receipt"]["cpu_time_ns"] for row in group),
                              work=median(r["instructions"] + r["rep_bytes"] for r in work))
    return result


def deadlines(references, edge_ratio, lower, upper):
    centers = set()
    for ref in references.values():
        centers.add(round(ref["native_ns"] * edge_ratio / 1_000_000))
        for price in (lower, upper):
            centers.add(-(-ref["work"] * edge_ratio * price // 1_000_000))
    return sorted({1, 2 * max(centers)} |
                  {ms for center in centers for ms in (center-1, center, center+1) if ms > 0})


def derive():
    parent = read(SOURCE / "plan.json")
    reg = read(SOURCE / "registration.json")
    require(sha((SOURCE / "registration.json").read_bytes()) == SOURCE_REG and
            sha((SOURCE / "plan.json").read_bytes()) == reg["payload"]["plan.json"], "different frozen graph prices")
    proto = read(HERE / "protocol.json")
    plan = {k: parent[k] for k in ("runtime","controller","lower","upper","policy","binding")}
    refs = reference(parent, proto)
    reference_input = parent["inputs"][str(proto["reference_vertices"])]["stdin"]
    ref_n, ref_extra, _, _ = map(int, reference_input.split())
    inputs = {}
    for args in proto["inputs"]:
        n, extra, _, _ = args
        require(str(n) not in parent["inputs"] and str(n) not in inputs, "reused graph")
        ms = deadlines(refs, Fraction(n+extra,ref_n+ref_extra), Fraction(plan["lower"]), Fraction(plan["upper"]))
        require(ms[-1] < proto["ample_ms"], "invalid ample deadline")
        inputs[str(n)] = dict(stdin=" ".join(map(str,args))+"\n",
                              expected_stdout=str(cutoffs.prepare.corpus["shortest_paths"](*args))+"\n",
                              limits_ms=ms+[proto["ample_ms"]])
    names = [s+".cpp" for s in proto["solvers"]] + ["graph.hpp", "../gce-qualified-judge/corpus/generator.hpp"]
    plan.update(protocol=proto, inputs=inputs, reference=refs, parent_registration_sha256=SOURCE_REG,
                reference_archive_sha256=SOURCE_RAW, sources={n:sha((HERE/n).read_bytes()) for n in names},
                flags=list(cutoffs.prepare.corpus["FLAGS"]))
    return plan, reg


def build(destination, compiler):
    plan, parent = derive()
    payload = cutoffs.prepare.guest_files()
    require(all(sha(blob) == parent["payload"][name] for name,blob in payload.items()), "different guest harness")
    plan["compiler"] = subprocess.check_output([compiler,"-dumpfullversion"], text=True).strip()
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp)/"Main"
        for solver in plan["protocol"]["solvers"]:
            subprocess.run([compiler,*plan["flags"],HERE/(solver+".cpp"),"-o",exe], check=True)
            payload["bin/"+solver] = exe.read_bytes()
            for data in plan["inputs"].values():
                require(subprocess.check_output([exe], input=data["stdin"], text=True) == data["expected_stdout"],
                        "contestant disagrees with independent oracle: "+solver)
    plan["binaries"] = {s:sha(payload["bin/"+s]) for s in plan["protocol"]["solvers"]}
    require(len(set(plan["binaries"].values())) == len(plan["binaries"]) and
            set(plan["binaries"].values()).isdisjoint(read(SOURCE/"plan.json")["binaries"].values()), "reused solver ELF")
    cutoffs.write_guest(payload, destination, plan, parent, HERE)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--compiler", default="g++")
    opts = parser.parse_args()
    build(opts.destination, opts.compiler)
