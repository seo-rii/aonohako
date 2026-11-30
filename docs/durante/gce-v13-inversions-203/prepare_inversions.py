"""Rebuild the registered submission bytes, scoped environments and public request bodies."""
import argparse
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "gce-v13-coin-loop-boundary"
ORIGINAL = HERE.parent / "gce-original-inversion-boundary"
CORPUS = HERE.parent / "gce-qualified-judge" / "corpus"
ANCESTOR = HERE.parent / "gce-v13-completed-successor"
sys.path.insert(0, str(PRIOR))
from replay_boundary import registration_and_roles
from prepare_boundary import encode, ordinary, read_archive, sha, write_guest


def read(path):
    return json.loads(path.read_bytes())


def spec():
    return read(HERE / "protocol.json")


def original():
    return read(ORIGINAL / "plan.json")


def submissions(s):
    return s["former_false_timeouts"] + s["slow"] + s["direct"] + list(s["novel"])


def change_role(data, public, stdin):
    role = json.loads(data)
    key = "AONOHAKO_DURANTE_JUDGE_CASES"
    registry = json.loads(role[key])
    s = spec()
    if len(registry["cases"]) != 22 or registry["schema"] != (2 if public else 1):
        raise ValueError("unexpected parent scope")
    template = registry["cases"][-1]
    binding = dict(template, problem_id=s["problem_id"], stdin_sha256=sha(stdin.encode()), time_ms=s["limit_ms"])
    if template.get("confirm_completed_cpu") != (True if public else None) or binding in registry["cases"]:
        raise ValueError("unexpected confirmation policy or duplicate case")
    registry["cases"].append(binding)
    role[key] = json.dumps(registry)
    return (json.dumps(role, sort_keys=True, indent=2) + "\n").encode()


def derive():
    s = spec()
    if sha((PRIOR / "registration.json").read_bytes()) != s["parent_registration_sha256"]:
        raise ValueError("unexpected parent registration")
    old, parent, roles = registration_and_roles(None)
    cases = original()["cases"]
    src = cases["original-fast"]
    stdin, answer = src["stdin"], src["expected_stdout"]
    if sha(stdin.encode()) != s["original_input_sha256"]:
        raise ValueError("unexpected original input")
    plan = {k: copy.deepcopy(old[k]) for k in ("runtime", "runtime_options_id", "models", "protocol", "corrected_controller")}
    solvers = submissions(s)
    retained = s["retained"]
    k, n, ms = s["case"], s["neighbor"], s["limit_ms"]
    cells = [[k, v, ms, "correct"] for v in solvers] + [[k, v, s["ample_ms"], "off-limit"] for v in solvers]
    cells += [[k, "hybrid1024", t, "off-limit"] for t in (ms - 1, ms + 1)]
    cells += [[n, "hybrid1024", ms, "off-limit"], *retained]
    plan["protocol"]["cells"] = cells
    plan["protocol"]["controller_sha256"] = old["corrected_controller"]
    plan["protocol"]["controller_commit"] = "d97298e84d1cb1adc1e190409ad180da25e90f7c"
    plan["inputs"] = {k: dict(stdin=stdin, expected_stdout=answer, limits_ms=[ms]),
                      n: dict(stdin=stdin + "\n", expected_stdout=answer, limits_ms=[])}
    plan["problem_ids"] = {k: s["problem_id"], n: s["problem_id"]}
    plan["binaries"] = {v: s["novel"][v]["binary_sha256"] if v in s["novel"] else cases["original-" + v]["binary_sha256"] for v in solvers}
    for key, solver, limit, mode in retained:
        if [key, solver, limit, mode] not in old["protocol"]["cells"]:
            raise ValueError("unregistered retained control")
        plan["problem_ids"][key] = old["problem_ids"][key]
        plan["inputs"][key] = old["inputs"][key]
        plan["binaries"][solver] = old["binaries"][solver]
    plan["protocol_sha256"] = sha((HERE / "protocol.json").read_bytes())
    return plan, parent, roles, {role: change_role(data, role == "controller", stdin) for role, data in roles.items()}


def compile_solvers(folder, plan):
    old, s = original(), spec()
    opts = old["build"]
    sources = {"fast": 2, "slow": 3, "wrong": 4}
    if sha((HERE / "radix.cpp").read_bytes()) != s["novel_source_sha256"]:
        raise ValueError("different prospective radix source")
    blobs = {}
    for name in submissions(s):
        if name in s["novel"]:
            source, flag = HERE / "radix.cpp", s["novel"][name]["flag"]
        elif name in sources:
            source, flag = CORPUS / "inversions.cpp", "-DSOLUTION=" + str(sources[name])
        else:
            source, flag = ORIGINAL / "variants.cpp", opts["variants"][name]
        target = folder / name
        flags = [flag] if flag else []
        subprocess.run(["g++", *opts["flags"], *flags, "-I", CORPUS, source, "-o", target], check=True)
        blob = target.read_bytes()
        expected = s["novel"][name]["stdout"] if name in s["novel"] else old["cases"]["original-" + name]["solver_stdout"]
        stdin = plan["inputs"][s["case"]]["stdin"]
        if sha(blob) != plan["binaries"][name]:
            raise ValueError(f"historical ELF differs for {name}")
        if subprocess.check_output([target], input=stdin.encode()) != expected.encode():
            raise ValueError(f"historical solution stdout differs for {name}")
        blobs["bin/" + name] = blob
    return blobs


def build(precursor, controller, destination):
    plan, parent, old_roles, new_roles = derive()
    precursor_files = read_archive(precursor, read(ANCESTOR / "registration.json"))
    names = ["baseline-controller-env.json", "bin/bundles", "bin/residue",
             "panel.py", "coin_panel.py", "confirm_panel.py", "pilot_panel.py", "shared_panel.py", "three_panel.py"]
    files = {n: precursor_files[n] for n in names}
    files["paths_roles.py"] = (HERE.parent / "gce-v13-paths-size39" / "paths_roles.py").read_bytes()
    if any(sha(b) != parent["payload"][n] for n, b in files.items()):
        raise ValueError("a historical runtime, solver or request-builder file differs")
    files["controller"] = controller.read_bytes()
    if sha(files["controller"]) != parent["payload"]["bin/re-controller"]:
        raise ValueError("different public controller")
    for role, data in old_roles.items():
        files[role + "-env.json"] = data
        files["size-" + role + "-env.json"] = new_roles[role]
    guest = precursor_files["guest.py"]
    edits = {
        b"from completed_panel import environment_for, ordinary, schedule": b"from paths_roles import environment_for\nfrom three_panel import ordinary, schedule",
        b"rep=rep,cell=cell,arm=arm,request_sha256": b"rep=rep,cell=cell,arm=arm,endpoint=arm,request_sha256",
    }
    for before, after in edits.items():
        if guest.count(before) != 1:
            raise ValueError("unexpected precursor guest")
        guest = guest.replace(before, after)
    compile(guest, "guest.py", "exec")
    files["guest.py"] = guest
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        files.update(compile_solvers(folder, plan))
        write_guest(folder, destination, plan, files, parent, request_builder=ordinary)
        (HERE / "registration.json").write_bytes((folder / "registration.json").read_bytes())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("precursor", "controller", "destination"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    build(args.precursor, args.controller, args.destination)
