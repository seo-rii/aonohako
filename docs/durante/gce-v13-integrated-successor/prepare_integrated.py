"""Replace the public controller in the registered ten-case experiment."""
import argparse
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "gce-v13-completed-successor"
sys.path.insert(0, str(PRIOR))
from prepare_completed import derive as original_plan, encode, load, ordinary, read_archive, sha, write_guest


def derive():
    spec = load(HERE / "protocol.json")
    parent = load(PRIOR / "registration.json")
    if sha((PRIOR / "registration.json").read_bytes()) != spec["previous_registration_sha256"]:
        raise ValueError("different completed-CPU registration")
    previous, _ = original_plan(parent["payload"]["bin/rolling"])
    if sha(encode(previous)) != parent["payload"]["plan.json"]:
        raise ValueError("different prior three-arm plan")
    controller = spec["controller"]
    plan = dict(previous, protocol=dict(previous["protocol"], controller_commit=controller["build_commit"],
                                       controller_sha256=controller["sha256"]),
                integration_protocol_sha256=sha((HERE / "protocol.json").read_bytes()))
    return plan, parent


def build(previous, controller, destination):
    plan, parent = derive()
    files = read_archive(previous, parent)
    files["controller"] = controller.read_bytes()
    if sha(files["controller"]) != plan["protocol"]["controller_sha256"]:
        raise ValueError("different integrated public controller")
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        write_guest(folder, destination, plan, files, parent, request_builder=ordinary)
        reg = load(folder / "registration.json")
        if (reg["request_sha256"] != parent["request_sha256"] or reg["expected_rows"] != {".": 486} or
                set(reg["payload"]) != set(parent["payload"]) or
                {k for k in reg["payload"] if reg["payload"][k] != parent["payload"][k]} != {"plan.json", "controller"}):
            raise ValueError("original public request, role, submission or harness bytes changed")
        (HERE / "registration.json").write_bytes((folder / "registration.json").read_bytes())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("previous", "controller", "destination"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    build(args.previous, args.controller, args.destination)
