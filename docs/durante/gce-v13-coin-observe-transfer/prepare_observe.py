"""Build the CPU1 panel from the existing #230 public controller and three static contestants."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

from observe_panel import request

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"gce-v13-paths-pilot"))
from prepare_pilot import encode, read_archive, sha, write_guest


def read(name):
    return json.loads((HERE/name).read_bytes())


def source():
    return json.loads((HERE.parent/"gce-v13-paths-size39/registration.json").read_bytes())


def plan_for(parent):
    p = read("protocol.json")
    assert p["source_archive_sha256"] == parent["archive_sha256"]
    for case in p["cases"].values():
        assert sha(case["stdin"].encode()) == case["input_sha256"] and sha(case["expected_stdout"].encode()) == case["stdout_sha256"]
    binaries = {s: parent["payload"]["bin/"+s] for s in p["solvers"]}
    return dict(p, binaries=binaries, protocol=dict(arms=p["arms"], repetitions=p["repetitions"],
                                                    cells=[[k,s] for k in p["cases"] for s in p["solvers"]]))


def build(source_archive, destination):
    parent = source()
    prior = read_archive(source_archive, parent)
    plan = plan_for(parent)
    files = {"controller": prior["bin/re-controller"], "guest.py": (HERE/"guest.py").read_bytes(),
             "observe_panel.py": (HERE/"observe_panel.py").read_bytes()}
    assert sha(files["controller"]) == plan["controller_sha256"]
    for solver in plan["solvers"]:
        name = "bin/" + solver
        files[name] = prior[name]
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        write_guest(folder,destination,plan,files,parent,request_builder=request)
        (HERE/"registration.json").write_bytes((folder/"registration.json").read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source_archive","destination"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    build(args.source_archive,args.destination)
