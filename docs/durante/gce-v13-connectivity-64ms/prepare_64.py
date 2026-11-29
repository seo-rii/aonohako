"""Freeze the 64 ms candidate and independently scoped complete-clock diagnostics."""
import argparse
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "gce-v13-dynamic-connectivity"
sys.path.insert(0, str(PRIOR))
from prepare_dc import REGISTRY, case_index, derive as prior_plan, encode, environment, load, sha
from prepare_pilot import read_archive, write_guest
from transfer_panel import ordinary


def derive(binaries):
    spec = load(HERE / "protocol.json")
    parent = load(PRIOR / "registration.json")
    known = load(PRIOR / "protocol.json")["solvers"]
    before, _ = prior_plan({n: parent["payload"]["bin/" + n] for n in [*known, "pointer_off_by_one"]})
    if sha((PRIOR / "registration.json").read_bytes()) != spec["discovery_registration"] or sha(encode(before)) != parent["payload"]["plan.json"]:
        raise ValueError("different dynamic-connectivity discovery registration")
    keys, names = spec["keys"], spec["new_solvers"]
    holdout = keys[-1]
    fixtures = runpy.run_path(str(HERE / "fixtures_holdout.py"))["fixtures"]()
    if set(fixtures) != {holdout} or before["dc_keys"] != keys[:-1] or set(binaries) != set(names):
        raise ValueError("different holdout or submissions")
    solvers = [*known, *names]
    ms, ample = spec["nominal_ms"], spec["diagnostic_ms"]
    inputs = dict(before["inputs"])
    for key in keys:
        inputs[key] = dict((fixtures if key == holdout else before["inputs"])[key], limits_ms=[ms])
    if len({inputs[k]["stdin"] for k in keys}) != len(keys):
        raise ValueError("duplicated input")
    scored, diagnostics, excluded = [], [], []
    for key in keys:
        scored.extend([key, s, ms, "correct"] for s in solvers)
        scored.append([key, "rollback", ms, "wrong"])
        diagnostics.extend([key, s, ample, "full-clock"] for s in solvers)
        excluded.extend([[key, "rollback", 32, "off-limit"], [key, "rollback", ms, "unregistered"],
                         [key, "rollback", ample, "off-limit"]])
    excluded.extend([[keys[0], "rollback", ms, "swap-successor"], ["linear", "block_jumps", 96, "swap-connectivity"]])
    legacy = [c for c in before["protocol"]["cells"] if c[0] not in before["dc_keys"] and c not in before["excluded"]]
    cells = scored + legacy + excluded + diagnostics
    if len(set(map(tuple, cells))) != len(cells):
        raise ValueError("duplicated request schedule")
    sources = [HERE / n for n in ("fixtures_holdout.py", "transfer_panel.py", "calibration.json", "reprice.py")]
    sources.extend(HERE / "solvers" / (n + ".cpp") for n in names)
    frozen = {str(p.relative_to(HERE)): sha(p.read_bytes()) for p in sources}
    frozen["../gce-v13-dynamic-connectivity/solvers/common.hpp"] = sha((PRIOR / "solvers/common.hpp").read_bytes())
    return dict(before, inputs=inputs, dc_keys=keys, dc_solvers=solvers, holdout_key=holdout,
                new_solvers=names, diagnostic_ms=ample, excluded=excluded, protocol=dict(before["protocol"], cells=cells),
                solvers={**before["solvers"], **{k: solvers for k in keys}},
                binaries={**before["binaries"], **binaries},
                problem_ids={**before["problem_ids"], holdout: before["problem_ids"][keys[0]]},
                sources=frozen, protocol_sha256=sha((HERE / "protocol.json").read_bytes())), parent


def roles(plan):
    files = {}
    for public, role in ((True, "controller"), (False, "worker")):
        regular = environment(plan, public)
        files[role + "-env.json"] = regular
        diag = json.loads(regular)
        book = json.loads(diag[REGISTRY])
        scopes = [dict(r, time_ms=plan["diagnostic_ms"]) for r in book["cases"]
                  if r["problem_id"] == plan["problem_ids"][plan["holdout_key"]]]
        if len(scopes) != len(plan["dc_keys"]):
            raise ValueError("unexpected diagnostic scope count")
        for r in scopes:
            r.pop("confirm_completed_cpu", None)
        book["cases"] = scopes
        diag[REGISTRY] = json.dumps(book)
        files["diagnostic-" + role + "-env.json"] = (json.dumps(diag, sort_keys=True, indent=2) + "\n").encode()
    return files


def guest(raw):
    edits = {
        b"from dc_panel import environment_for, ordinary, schedule": b"from transfer_panel import endpoint_arm, environment_for, ordinary, schedule",
        b'enumerate(plan["protocol"]["arms"])': b'enumerate([*plan["protocol"]["arms"], "diagnostic"])',
        b'result,stdout = api.post(endpoints[arm],': b'target = endpoint_arm(arm,cell)\n            result,stdout = api.post(endpoints[target],',
        b'dict(index=index,rep=rep,cell=cell,arm=arm,': b'dict(index=index,rep=rep,cell=cell,arm=arm,endpoint=target,',
    }
    for old, new in edits.items():
        if raw.count(old) != 1:
            raise ValueError("different ordinary guest")
        raw = raw.replace(old, new)
    return raw


def build(previous, output, compiler):
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        compiled = {}
        for n in load(HERE / "protocol.json")["new_solvers"]:
            exe = folder / n
            subprocess.run([compiler, *load(PRIOR / "protocol.json")["flags"], HERE / "solvers" / (n + ".cpp"), "-o", exe], check=True)
            compiled[n] = exe.read_bytes()
        plan, parent = derive({k: sha(v) for k, v in compiled.items()})
        files = read_archive(previous, parent)
        files.update({"bin/" + k: v for k, v in compiled.items()})
        files.update(roles(plan))
        files["guest.py"] = guest(files["guest.py"])
        files["transfer_panel.py"] = (HERE / "transfer_panel.py").read_bytes()
        write_guest(folder, output, plan, files, parent, request_builder=ordinary)
        (HERE / "registration.json").write_bytes((folder / "registration.json").read_bytes())
        (HERE / "cases.json").write_bytes(encode(case_index(plan)))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("previous", type=Path)
    cli.add_argument("destination", type=Path)
    cli.add_argument("--compiler", default="g++")
    args = cli.parse_args()
    build(args.previous, args.destination, args.compiler)
