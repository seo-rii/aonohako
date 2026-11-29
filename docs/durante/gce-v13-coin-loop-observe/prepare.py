"""Build the registered public overlay using the unchanged #232 worker and controller."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "gce-v13-coin-observe-transfer"
sys.path.insert(0, str(BASE))
from observe_panel import request
from prepare_observe import encode, read_archive, sha
from prepare_pilot import write_guest
from replay_observe import registration as base_registration, require


def plan():
    prior, registration = base_registration(None)
    protocol = (HERE/"protocol.json").read_bytes()
    require(sha(protocol) == "8782997beb0a3d32a96c98c5bf4a6bd85f94afcdb640abb432073271af742908", "changed model registration")
    frozen = json.loads(protocol)
    require(frozen["public_parent_archive_sha256"] == registration["archive_sha256"], "unknown public source")
    cases, sites, solvers = frozen["cases"], frozen["site_models"], prior["solvers"]
    require(set(sites) == set(solvers) and len(cases) == 6 and
            all(sites[s]["elf_sha256"] == prior["binaries"][s] for s in solvers), "nonmatching study executables")
    cells = [[case, s] for case in cases for s in solvers]
    for case in cases.values():
        require(sha(case["stdin"].encode()) == case["input_sha256"] and
                sha(case["expected_stdout"].encode()) == case["stdout_sha256"] and
                set(case["visits"]) == set(solvers) and all(type(n) is int and n > 0 for n in case["visits"].values()),
                "unmatched input, answer or loop count")
    # Keep service roles, controller, runtime and every timing coefficient from the registered parent.
    p = {key: prior[key] for key in ("durante_freeze", "runtime", "controller_sha256", "nominal_limits", "resource_limits",
                                     "solvers", "binaries", "fitted", "public", "arms", "repetitions")}
    p.update(cases=cases, site_models=sites, protocol=dict(arms=p["arms"], repetitions=p["repetitions"], cells=cells))
    return p, registration


def build(source, destination):
    p, parent = plan()
    blobs = read_archive(source, parent)
    del blobs["plan.json"]
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        write_guest(folder, destination, p, blobs, parent, request_builder=request)
        return (folder/"registration.json").read_bytes()


def verify_sources(folder):
    frozen = json.loads((HERE/"protocol.json").read_bytes())
    registered = folder/"registration.json"
    results = folder/"results.json"
    require(sha(registered.read_bytes()) == frozen["durante_registration_sha256"] and
            sha(results.read_bytes()) == frozen["durante_results_sha256"] and
            sha((folder/"evidence/primary/guest.tar.gz").read_bytes()) == frozen["standalone_primary_raw_sha256"],
            "different standalone source")
    reg = json.loads(registered.read_bytes())
    primary = json.loads(results.read_bytes())["primary"]
    p, _ = plan()
    require(primary["shared"] == p["fitted"], "different shared model")
    bins = {f["file"]:f["sha256"] for f in reg["files"]}
    for solver, model in primary["historical_models"].items():
        expected = dict(elf_sha256=bins["bin/"+solver], site=int(model["hottest"]), training_cases=model["training_cases"],
                        binary_hot=model["prices"]["binary_hot"], binary_work_hot=model["prices"]["binary_work_hot"])
        require(p["site_models"][solver] == expected, "different historical site or prices")
    fresh = {(r["case"],r["solver"]): r for r in reg["cases"] if r["split"] == "fresh"}
    for cell in primary["cells"]:
        name, solver = cell["case"], cell["solver"]
        case, source = p["cases"][name], fresh.pop((name,solver))
        require(cell["histogram_repeats_identical"] and cell["hottest_site_visits"] == case["visits"][solver] and
                all(source[k] == case[k] for k in ("input_sha256", "stdout_sha256")), "different loop observation")
    require(not fresh and len(primary["cells"]) == 18, "incomplete standalone join")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--verify-durante", type=Path, metavar="STUDY_DIRECTORY")
    cli.add_argument("source", type=Path, nargs="?")
    cli.add_argument("destination", type=Path, nargs="?")
    args = cli.parse_args()
    if args.verify_durante:
        verify_sources(args.verify_durante)
    if args.source and args.destination:
        generated = build(args.source, args.destination)
        path = HERE/"registration.json"
        if path.exists():
            require(generated == path.read_bytes(), "overlay differs from registration")
        else:
            path.write_bytes(generated)
    elif args.source or args.destination or not args.verify_durante:
        cli.error("provide both the #232 source overlay and a fresh destination, or --verify-durante")
