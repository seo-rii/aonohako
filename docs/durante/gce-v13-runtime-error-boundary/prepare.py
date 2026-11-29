"""Build the two ordinary contestant exits and freeze identical A/B/native HTTP requests."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "gce-v13-connectivity-64ms"
SOURCE = HERE.parent / "gce-v13-functional-successor" / "solvers"
sys.path.insert(0, str(PREVIOUS))
from prepare_64 import derive as previous_plan, encode, load, ordinary, read_archive, sha, write_guest

NAMES = ("pointer", "block_jumps")


def derive(binaries, candidate):
    spec = load(HERE / "protocol.json")
    parent = load(PREVIOUS / "registration.json")
    if sha((PREVIOUS / "registration.json").read_bytes()) != spec["prior_registration"]:
        raise ValueError("unexpected reference registration")
    old, _ = previous_plan({n: parent["payload"]["bin/" + n] for n in load(PREVIOUS / "protocol.json")["new_solvers"]})
    if sha(encode(old)) != parent["payload"]["plan.json"]:
        raise ValueError("unexpected prior plan")
    cells = [[key, fast, ms, "correct"] for key, ms, fast, _, _ in old["retained"]]
    cells.extend([key, "rollback", 64, "correct"] for key in old["dc_keys"])
    for key in old["successor_keys"]:
        cells.append([key, "block_jumps", 96, "correct"])
        for name in NAMES:
            cells.extend([[key, name + "_nonzero", 96, "correct"], [key, name + "_nonzero", 1000, "off-limit"]])
    cells.extend([["dc-tree", "rollback", 64, "wrong"], ["dc-ordered", "component_scan", 64, "correct"],
                  ["linear", "pointer_off_by_one", 96, "wrong-submission"]])
    protocol = dict(old["protocol"], cells=cells, arms=["native", "baseline", "candidate"])
    return dict(old, protocol=protocol, binaries=dict(old["binaries"], **binaries), corrected_controller=candidate,
                protocol_sha256=sha((HERE / "protocol.json").read_bytes())), parent


def guest(raw):
    edits = {
        b'from transfer_panel import endpoint_arm, environment_for, ordinary, schedule': b'from dc_panel import ordinary, schedule\nfrom completed_panel import environment_for',
        b'enumerate([*plan["protocol"]["arms"], "diagnostic"])': b'enumerate(plan["protocol"]["arms"])',
        b'    out = ROOT/"output"': b'    fixed_path = ROOT/"bin"/"re-controller"\n    api.require(sha(fixed_path.read_bytes()) == plan["corrected_controller"], "wrong corrected controller")\n    fixed = argparse.Namespace(server=str(fixed_path),**options)\n    out = ROOT/"output"',
        b'api.server(controller,port+1': b'api.server(fixed if arm=="candidate" else controller,port+1',
        b'            target = endpoint_arm(arm,cell)': b'            target = arm',
    }
    for old, new in edits.items():
        if raw.count(old) != 1:
            raise ValueError("different ancestor guest")
        raw = raw.replace(old, new)
    return raw


def build(before, controller, output):
    parent = load(PREVIOUS / "registration.json")
    files = read_archive(before, parent)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        binaries = {}
        for n in NAMES:
            original = (SOURCE / (n + ".cpp")).read_text()
            if not original.endswith("}\n") or original.count("int main()") != 1:
                raise ValueError("unexpected original contestant source")
            src = folder / (n + ".cpp")
            src.write_text(original[:-2] + "    return 1;\n}\n")
            target = folder / n
            subprocess.run(["g++", "-std=c++20", "-O2", "-pipe", "-static", "-s", "-Wl,--build-id=none", "-I", SOURCE, src, "-o", target], check=True)
            binaries[n + "_nonzero"] = target.read_bytes()
        fixed = controller.read_bytes()
        plan, _ = derive({n: sha(v) for n, v in binaries.items()}, sha(fixed))
        files.update({"bin/" + n: v for n, v in binaries.items()})
        files["bin/re-controller"] = fixed
        files["guest.py"] = guest(files["guest.py"])
        files["baseline-controller-env.json"] = files["controller-env.json"]
        write_guest(folder, output, plan, files, parent, request_builder=ordinary)
        (HERE / "registration.json").write_bytes((folder / "registration.json").read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("previous", "controller", "output"):
        parser.add_argument(name, type=Path)
    a = parser.parse_args()
    build(a.previous, a.controller, a.output)
