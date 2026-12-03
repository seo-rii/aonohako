"""Verify a pairwise obstruction to a globally nondecreasing price on the listed ordinary measurements."""

import argparse
from collections import defaultdict
from fractions import Fraction
import gzip
from io import BytesIO
import json
from pathlib import Path
from statistics import median

from replay import HERE, paired


def certificate(requests):
    common = paired.common
    names = ("native-coins-1", "native-grid-4")
    meta = {r["case_id"]: r for r in common.read(HERE / "request-manifest.json")["cases"]}
    primary = common.read(HERE / "results.json")["cases"]
    vectors = {}
    for name in names:
        wire = gzip.decompress((requests / (name + ".json.gz")).read_bytes())
        assert common.digest(wire) == meta[name]["request_sha256"]
        case = json.loads(wire)
        vectors[name] = dict(stdin_bytes=len(case["stdin"].encode()), stdout_bytes=len(case["expected_stdout"].encode()),
                             startup_ns=Fraction(*primary[name]["estimate_ns"]))
    controls = common.read(HERE.parents[2] / "python/aonohako/component_reference.json")["medians"]
    rates = {}
    slots = defaultdict(lambda: defaultdict(list))
    for row in common.lines(HERE / "evidence/cloud/http.jsonl.gz"):
        if row["path"] == "/internal/clock-probes":
            body = json.loads(row["response_body"])
            rates[row["slot"]] = common._scales(controls, body["probes"], body["component_probes"])
        elif row["path"] == "/execute" and row["phase"] in names:
            name, slot = row["phase"], row["slot"]
            assert row["request_sha256"] == meta[name]["request_sha256"] and row["rep"] == len(slots[name][slot])
            audit = common.require_match(common._terminal(BytesIO(row["response_body"].encode())), meta[name])
            u = audit["wait_user_ns"] - audit["rusage_baseline_user_ns"]
            s = audit["wait_system_ns"] - audit["rusage_baseline_system_ns"]
            assert u + s == audit["wait_target_ns"]
            slots[name][slot].append(dict(raw_ns=u+s, scaled_user_ns=rates[slot].user*u,
                                          scaled_system_ns=rates[slot].system*s, minor_faults=audit["wait_target_minor_faults"],
                                          max_rss_kb=audit["wait_max_rss_kb"],
                                          sampled_anon_kb=audit.get("sampled_anon_rss_peak_kb", 0)))
    for name in names:
        data = slots[name]
        assert set(data) == set(range(5)) and all(len(attempts) == 3 for attempts in data.values())
        for field in data[0][0]:
            vectors[name][field] = sorted(median(sample[field] for sample in attempts) for attempts in data.values())[1]
    first, second = names
    assert all(value <= vectors[second][key] for key,value in vectors[first].items())
    large, small = [primary[n]["gce_median_ns"] for n in names]
    assert large > small
    e = Fraction(large-small, large+small)
    return dict(pair=names, ordinary_ns=[large,small], floor=e.as_integer_ratio(), floor_pct=float(100*e),
                features={n: {k: Fraction(v).as_integer_ratio() for k,v in vs.items()} for n,vs in vectors.items()})


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("verification requires assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("requests", type=Path, help="ordinary request export from packet.py")
    print(json.dumps(certificate(parser.parse_args().requests), sort_keys=True, indent=2))
