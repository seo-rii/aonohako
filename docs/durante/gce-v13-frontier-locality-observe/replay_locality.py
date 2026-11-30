"""Replay the frozen locality forecasts and matched permutation contrasts on public judging."""
import argparse
import json
from pathlib import Path
import sys
import tarfile

from prepare_locality import HERE, PREVIOUS, plan, protocol
from replay_fill import BASE, encode, profiled_sites, read_verified, registered_payload, require, score_public, sha

EVIDENCE = HERE / "evidence"
FREEZE = "e1eb309ed156e2c5e3f8a984d466dd3ee3ff9d09"
REGISTRATION = "0a6172ad72592ddd23466b49824bf5c913147b7d77a0187a33a17631fe8f11ff"
STANDALONE_RAW = "2f919497e2a27066132be390234c6b57543d6ca1a1e04f5cda58ef30e828c47b"
STANDALONE_RESULTS = "5b05a2d35bc8b9bb2895b3b24cd9e54845b4bee880077e57d6cbb8adcbbbc2dd"
SITE_READ = 16024
MODELS = ("fill_interpolation", "refit_queue", "bounds_rejections", "visited_misses")


def frozen_estimates(spec, features):
    q, f = features["queue_visits"], features["fill_visits"]
    e, m = q - features["visited_reads"], features["shadow_misses"]
    knots = spec["startup_knots"]
    for (low, yl),(high, yh) in zip(knots, knots[1:]):
        if low <= f <= high:
            startup = yl + (f-low)/(high-low)*(yh-yl)
            return {name: startup + (coef["queue"]*q + coef["rejections"]*e + coef["misses"]*m)
                    for name, coef in spec["rates"].items()}
    return {name:None for name in spec["rates"]}


def verify_predictions(spec):
    cases = spec["cases"]
    features = spec["features"]
    prices = spec["forecast_ns"]
    require(features.keys() == prices.keys() == cases.keys(), "incomplete public forecasts or features")
    original = {}
    for name, f in features.items():
        require(set(prices[name]) == set(MODELS) and frozen_estimates(spec, f) == prices[name],
                "different frozen locality estimate")
        original[name] = dict(queue_visits=f["queue_visits"], fill_visits=f["fill_visits"],
                              reads=f["visited_reads"], misses=f["shadow_misses"],
                              input_sha256=cases[name]["input_sha256"], forecast_ns=prices[name])
    raw = (json.dumps(original, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()
    require(sha(raw) == spec["durante_predictions_sha256"], "different Durante preregistered predictions")


def join_profiles(spec):
    cases = spec["cases"]
    reg = read_verified(EVIDENCE / "standalone-registration.json", spec["durante_registration_sha256"])
    files = {f["file"]: f["sha256"] for f in reg["files"]}
    manifest = {c["case"]:c for c in reg["cases"]}
    require(files["bin/frontier"] == spec["elf_sha256"] and files["profile/libfrontier_locality.so"] == spec["observer_sha256"]
            and cases.keys() == manifest.keys(), "different registered executable, observer or inputs")
    for name,c in cases.items():
        require(manifest[name]["split"] == "holdout" and files["inputs/"+name] == c["input_sha256"] and
                reg["expected"][name] == c["stdout_sha256"] and
                all(manifest[name][k] == c[k] for k in ("input_sha256","stdout_sha256","family","scale","target")),
                "different public input or expected answer")
    archive = EVIDENCE / "standalone-primary.tar.gz"
    # The branch immediately after the visited read executes once for each eligible read.
    branches = profiled_sites(archive, STANDALONE_RAW, cases, (16013,919126,16027))
    available = {name:{} for name in cases}
    with tarfile.open(archive) as src:
        for trial in map(json.loads, src.extractfile("output/trials.jsonl")):
            if trial["mode"] != "locality":
                continue
            name, rep = trial["graph"], trial["rep"]
            raw = src.extractfile(f"output/t{trial['index']:03d}/locality.json").read()
            r = json.loads(raw)
            require(name in cases and rep not in available[name] and trial["solver"] == "frontier" and
                    trial["stdout_sha256"] == cases[name]["stdout_sha256"] and sha(raw) == trial["locality_sha256"],
                    "different or duplicate locality sample")
            metadata = dict(schema=1, complete=True, cpuid_profile="x86-64-v2", pid=trial["pid"], threads=1,
                            read_site=SITE_READ, line_bytes=64, sets=512)
            require(set(r) == set(metadata) | {"reads","misses"} and
                    all(type(r[k]) is type(v) and r[k] == v for k,v in metadata.items()) and
                    type(r["reads"]) is type(r["misses"]) is int and 0 <= r["misses"] <= r["reads"] < 2**62,
                    "invalid standalone locality observation")
            available[name][rep] = r["reads"], r["misses"]
    for name, reps in available.items():
        expected = spec["features"][name]
        require(set(reps) == {0,1} and reps[0] == reps[1] == (expected["visited_reads"], expected["shadow_misses"]) and
                branches[name] == (expected["queue_visits"],expected["fill_visits"],expected["visited_reads"]),
                "standalone profiles differ from blind counts")


def verify_durante(folder, spec):
    require(sha((folder/"score.py").read_bytes()) == spec["durante_score_sha256"] and
            sha((folder/"historical.json").read_bytes()) == spec["durante_history_sha256"] and
            sha((folder/"predictions.json").read_bytes()) == spec["durante_predictions_sha256"] and
            sha((folder/"registration.json").read_bytes()) == spec["durante_registration_sha256"] and
            sha((folder/"evidence/primary/guest.tar.gz").read_bytes()) == STANDALONE_RAW, "different Durante source")
    results = read_verified(folder/"results.json", STANDALONE_RESULTS)
    for phase in ("primary", "repeat"):
        official = results[phase]
        cells = {r["case"]:r for r in official["cells"]}
        require(cells.keys() == spec["features"].keys(), "different standalone cases")
        model = official["model"]
        require([[k["fill_visits"],k["startup_ns"]] for k in model["knots"]] == spec["startup_knots"] and
                model["ns_per_queue_visit"] == spec["rates"]["fill_interpolation"]["queue"] and
                all(spec["rates"][m][k] == price for m,terms in model["prices"].items() for k,price in terms.items()),
                "different Durante coefficients")
        for name,row in cells.items():
            f = spec["features"][name]
            require(row["input_sha256"] == spec["cases"][name]["input_sha256"] and
                    (row["queue_visits"],row["fill_visits"],row["reads"],row["misses"]) ==
                    (f["queue_visits"],f["fill_visits"],f["visited_reads"],f["shadow_misses"]) and
                    row["forecast_ns"] == spec["forecast_ns"][name], "different standalone counts or forecasts")


def sign(x):
    return (x > 0) - (x < 0)


def paired_contrasts(cells, models):
    rows = {(c["family"], c["scale"]): c for c in cells}
    pairs = []
    for width in ("narrow", "wide"):
        for scale in (2,11,41):
            a,b = [rows[f"{width}-{direction}", scale] for direction in ("forward","reverse")]
            require(all(a[k] == b[k] for k in ("queue_visits","fill_visits","visited_reads","allocated_bytes")),
                    "permutations have different search sizes or eligible read counts")
            native = b["independent_median_ns"] - a["independent_median_ns"]
            forward, reverse = a["independent_native_ns"], b["independent_native_ns"]
            gap = {}
            for model in models:
                values = [c.get("forecast_ns",{}).get(model) for c in (a,b)]
                gap[model] = None if None in values else values[1]-values[0]
            pairs.append(dict(width=width, scale=scale, misses_forward=a["shadow_misses"], misses_reverse=b["shadow_misses"],
                              reverse_minus_forward_native_ns=native, reverse_minus_forward_forecast_ns=gap,
                              native_ranges_separate=min(forward)>max(reverse) or min(reverse)>max(forward),
                              direction_agrees={m:None if v is None else sign(v) == sign(native) for m,v in gap.items()}))
    return pairs


def replay(payload=None, durante=None):
    spec = protocol()
    p,reg = registered_payload(*plan(), HERE, REGISTRATION, payload)
    join_profiles(spec)
    proof = dict(commit=spec["durante_preregistration"],
                 files={"registration.json":spec["durante_registration_sha256"],
                        "score.py":spec["durante_score_sha256"], "historical.json":spec["durante_history_sha256"],
                        "predictions.json":spec["durante_predictions_sha256"]})
    hosts = json.loads((EVIDENCE/"infrastructure.json").read_bytes())
    require(all(host["standalone_preregistration"] == proof for host in hosts.values()), "different model at launch")
    prices = spec["forecast_ns"]
    verify_predictions(spec)
    if durante:
        verify_durante(durante, spec)
    attributes = {name:dict(family=c["family"], scale=c["scale"], allocated_bytes=c["target"]+1, **spec["features"][name])
                  for name,c in spec["cases"].items()}
    history = [BASE/"evidence", HERE.parent/"gce-v13-frontier-short-observe/evidence", PREVIOUS/"evidence"]
    result = score_public(p, reg, EVIDENCE, FREEZE, history, prices, attributes)
    for boot in result["boots"].values():
        boot["permutation_pairs"] = paired_contrasts(boot["cells"], boot["overall"])
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--payload", type=Path)
    cli.add_argument("--durante", type=Path, metavar="FRONTIER_LOCALITY_CLOCK_DIR")
    cli.add_argument("--verify", action="store_true")
    args = cli.parse_args()
    result = replay(args.payload, args.durante)
    if args.verify:
        require(result == json.loads((HERE/"results.json").read_bytes()), "published results differ")
        print("Verified", result["requests"], "public requests, 72 standalone profiles and twelve paired contrasts.")
    else:
        sys.stdout.buffer.write(encode(result))
