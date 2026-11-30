"""Compare the registered two-site forecasts with independent public native CPU."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from prepare_fill import HERE, PREVIOUS, protocol, public_plan, require, sha
from prepare import BASE, encode, protocol as previous_protocol
from replay import DURANTE_RESULTS as CALIBRATION_RESULTS
from replay import price_samples, profiled_sites, public_boots, registered_payload, support_summary
from replay_observe import PUBLIC_MODELS, summarize

FREEZE = "499afd183072929ac37462eca6482d17afd60d39"
REGISTRATION = "aba3c364fccbb62524970843e5b8e42f765605a217ee6c9a05a3ef09d66c510d"
RAW = "3ece6ff805b4e03fb29c2c21ba0791bc444687c4825a25aa4eedfa798ab41176"
RESULTS = "d18ae76505604ad8a8f8df8f3f14c44bdd802de9fc4a3c1ab57cb376ae08ff31"
ESTIMATOR = "7b57cd9a3156aef586228918715076c5aaa85fdc149cd6f6b32d8dfaecbbce0a"
RECEIPTS = "1dedb1edbca8e811e4d20fcd7c3bed128fe270bd56ab42b3ac972506e0946373"
EVIDENCE = HERE / "evidence"
FILL = "fill_interpolation"


def read_verified(path, digest):
    raw = path.read_bytes()
    require(sha(raw) == digest, f"different {path.name}")
    return json.loads(raw)


def forecast(model, h, f, allocated):
    times = {name:p["offset_ns"] + p["ns_per_visit"]*h + p["ns_per_allocated_byte"]*allocated
             for name,p in model["comparators"].items()}
    times[FILL] = None
    for left, right in zip(model["knots"], model["knots"][1:]):
        low, high = left["fill_visits"], right["fill_visits"]
        if low <= f <= high:
            fraction = (f-low)/(high-low)
            startup = left["startup_ns"] + fraction*(right["startup_ns"]-left["startup_ns"])
            times[FILL] = startup + model["ns_per_queue_visit"]*h
            break
    return times


def join(spec):
    source = read_verified(EVIDENCE / "standalone-registration.json", spec["durante_registration_sha256"])
    receipts = read_verified(EVIDENCE / "input-estimates.json", RECEIPTS)
    registered = {c["case"]: c for c in source["cases"] if c["split"] == "holdout"}
    files = {f["file"]: f["sha256"] for f in source["files"]}
    cases, model = spec["cases"], spec["model"]
    require(cases.keys() == registered.keys() == receipts.keys() and files["bin/frontier"] == spec["elf_sha256"] and
            not set(model["prior_input_hashes"]).intersection(c["input_sha256"] for c in cases.values()),
            "different held-out ELF or inputs")
    sites = int(model["queue_site"]), int(model["fill_site"])
    visits = profiled_sites(EVIDENCE / "standalone-primary.tar.gz", RAW, cases, sites)
    support = [int(model["knots"][i]["fill_visits"]) for i in (0, -1)]
    runtime_registration = previous_protocol()["durante_registration_sha256"]
    prices = {}
    for name, case in cases.items():
        h, f = visits[name]
        r = receipts[name]
        prices[name] = forecast(model, h, f, case["target"]+1)
        require(all(registered[name][k] == case[k] for k in ("scale","family","input_sha256","target","stdout_sha256"))
                and files["inputs/"+name] == case["input_sha256"] == r["stdin_sha256"] and
                source["expected"][name] == case["stdout_sha256"] == r["stdout_sha256"], "different stdin or answer")
        require(r["authority"] == "diagnostic_only" and r["reference"] == "AMD Milan, single hardware thread" and
                r["calibration_results_sha256"] == CALIBRATION_RESULTS and
                r["runtime_registration_sha256"] == runtime_registration and
                r["executable_sha256"] == spec["elf_sha256"] and (r["queue_site"],r["fill_site"]) == sites and
                (r["queue_visits"],r["fill_visits"]) == (h,f) and r["fill_support"] == support and
                r["forecast_ns"] == prices[name][FILL] and
                r["state"] == ("priced" if prices[name][FILL] is not None else "outside_fill_range"),
                "different standalone and CLI estimate")
    return visits, prices, receipts


def verify_source(folder, spec, visits, prices, receipts, registered_files):
    require(sha((folder/"score.py").read_bytes()) == spec["durante_score_sha256"] and
            sha((folder/"registration.json").read_bytes()) == spec["durante_registration_sha256"] and
            sha((folder/"evidence/primary/guest.tar.gz").read_bytes()) == RAW, "different Durante source")
    results = read_verified(folder/"results.json", RESULTS)
    for phase in ("primary","repeat"):
        report = results[phase]
        cells = {c["case"]: c for c in report["cells"]}
        require(spec["model"] == report["model"] and cells.keys() == visits.keys(), "different historical model or inputs")
        for name,c in cells.items():
            require((c["queue_visits"],c["fill_visits"]) == visits[name] and c["input_sha256"] == spec["cases"][name]["input_sha256"]
                    and {k:c["forecast_ns"][k] for k in prices[name]} == prices[name], "different official forecast")
    if registered_files is not None:
        cli = folder/"estimate_input.py"
        require(sha(cli.read_bytes()) == ESTIMATOR, "different Durante single-input estimator")
        for name,c in spec["cases"].items():
            run = subprocess.run([sys.executable,"-B",cli,"--registered-files",registered_files,"--stdin","-"],
                                 input=c["stdin"].encode(), capture_output=True, check=True)
            require(not run.stderr and json.loads(run.stdout) == receipts[name], "rerun differs from archived estimator")


def replay(payload=None, durante=None, registered_files=None):
    spec = protocol()
    p, reg = registered_payload(*public_plan(spec), HERE, REGISTRATION, payload)
    visits, prices, receipts = join(spec)
    require(durante is not None or registered_files is None, "--registered-files needs --durante")
    if durante is not None:
        verify_source(durante, spec, visits, prices, receipts, registered_files)
    attributes = {}
    for name, (h,f) in visits.items():
        c = spec["cases"][name]
        attributes[name] = dict(family=c["family"], scale=c["scale"], queue_visits=h, fill_visits=f,
                                allocated_bytes=c["target"]+1)
    return score_public(p, reg, EVIDENCE, FREEZE, [BASE/"evidence", PREVIOUS/"evidence"], prices, attributes)


def score_public(p, reg, evidence, freeze, earlier, prices, attributes):
    models = (*PUBLIC_MODELS, *next(iter(prices.values())))
    boots = {}
    for phase, paired, rows in public_boots(p, reg, evidence, freeze, earlier):
        price_samples(p, paired, rows, prices)
        boot = summarize(p, paired, models)
        boot["shared_interpolation"] = support_summary(boot["cells"])
        for cell in boot["cells"]:
            cell.update(attributes[cell["case"]])
        for model in models:
            coverage = dict(cases=len(boot["cells"]), priced=sum(c["complete"] and c["forecast_ns"][model] is not None
                                                               for c in boot["cells"]))
            boot["overall"][model].update(coverage)
            boot["by_solver"]["frontier"][model].update(coverage)
        boots[phase] = boot
    return dict(requests=sum(sum(b["request_counts"].values()) for b in boots.values()), boots=boots)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload", type=Path)
    cli.add_argument("--durante", type=Path, metavar="FRONTIER_FILL_CLOCK_DIR")
    cli.add_argument("--registered-files", type=Path)
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    result = replay(args.payload, args.durante, args.registered_files)
    if args.verify:
        require(result == json.loads((HERE/"results.json").read_bytes()), "published results differ")
        print("Verified", result["requests"], "public requests, 24 standalone profiles and 12 CLI estimates.")
    else:
        sys.stdout.buffer.write(encode(result))
