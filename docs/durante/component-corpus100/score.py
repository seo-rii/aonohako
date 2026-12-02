"""Recompute the 100-case gate from matched Cloud Run and ordinary GCE HTTP responses."""

import gzip
import importlib.util
import json
import lzma
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "evidence"
sys.path.insert(0, str(HERE.parents[2] / "python"))
from aonohako.component import _scales
from aonohako.http_fleet import _terminal

FREEZE = "115879101626a29fd169c99b821358312523fa35"
HASH = "8416a678038572ffe8b0b487c76ddfb5d8c1bca25e936a991e556a21ddf6d0e1"
BAND = Fraction(3, 10)


def digest(data):
    return sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def lines(path):
    opener = gzip.open
    compact = path.with_suffix(".xz")
    if compact.exists():
        if path.exists():
            raise ValueError(f"ambiguous encodings for {path}")
        path, opener = compact, lzma.open
    with opener(path, "rb") as stream:
        for line in stream:
            yield json.loads(line)


def price_function():
    path = HERE.parent / "component-target-page-alignment/analyze.py"
    spec = importlib.util.spec_from_file_location("page_alignment", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.launch_prices


def require_match(term, case):
    assert term["status"] == "Accepted" and term["verdict_source"] == "stdout" and term["exit_code"] == 0
    assert not term.get("stdout_truncated") and digest(term["stdout"].encode()) == case["expected_sha256"]
    assert not term.get("work_measurement") and not term.get("cpu_time_normalization")
    audit = term["cpu_accounting"]
    assert audit["selected_source"] == "wait_rusage" and 0 < audit["wait_target_ns"] == term["cpu_time_ns"]
    assert audit["wait_user_ns"] + audit["wait_system_ns"] - audit["rusage_baseline_ns"] == audit["wait_target_ns"]
    return audit


def pinned(reg, cases, *, home=None, freeze=FREEZE, registration_sha=HASH):
    home = home if home is not None else EVIDENCE / "gce"
    identity = read(home / "identity.json")
    assert identity["runtime"] == "ordinary" and identity["worker"]["affinity"] == [1]
    kernel = identity["kernel"]
    assert kernel["cpu1_thread_siblings"] == "1" and kernel["models"] == ["AMD EPYC 7B13"]
    platform = read(home / "platform.json")
    assert platform["cpu_platform"] == "AMD Milan" and platform["threads_per_core"] == 1
    assert platform["oci_source_manifest_sha256"] == reg["image"].split("@sha256:")[1]
    removed = read(home / "independent-deletion.json")
    assert removed["results"] == {"instances": 404, "disks": 404} and removed["private_key_removed"]
    for k in ("server_sha256", "request_manifest_sha256", "runtime_bundle_sha256"):
        assert identity[k] == reg[k]
    assert identity["freeze"] == freeze and identity["registration_sha256"] == registration_sha
    out = defaultdict(list)
    sequence = reg["case_order"] * reg["gce_repeats"]
    pairs = zip(sequence, lines(home / "trials.jsonl.gz"), lines(home / "raw-sse.jsonl.gz"), strict=True)
    for i, (name, rec, frame) in enumerate(pairs):
        assert (rec["case"], rec["rep"], rec["ordinal"]) == (name, i // len(cases) + 1, i + 1)
        assert rec["worker_nonce"] == identity["worker"]["worker_nonce"] and rec["boot_id"] == kernel["boot_id"]
        c = cases[name]
        assert rec["artifacts"] == c["artifact_digests"]
        for k in ("request_sha256", "input_sha256", "expected_sha256"):
            assert rec[k] == c[k]
        data = frame["response_body"].encode()
        assert frame["ordinal"] == i + 1 and digest(data) == rec["sse_sha256"]
        t = _terminal(BytesIO(data))
        if not rec["valid"]:
            out[name].append(None)
            continue
        audit = require_match(t, c)
        assert rec["accounting"] == audit and rec["cpu_ns"] == audit["wait_target_ns"]
        out[name].append(rec["cpu_ns"])
    return out


def cloud(reg, cases, *, folder=None, freeze=FREEZE, completed_price=None, completed_launches=None, case_price=None):
    folder = folder if folder is not None else EVIDENCE / "cloud"
    enrolled = read(folder / "enrollment.json")
    identities = [w["instance"] for w in enrolled]
    assert len(enrolled) == len(set(identities)) == len({w["uid"] for w in enrolled}) == reg["workers"]
    deleted = read(folder / "independent-deletion.json")
    for slot, (w, d) in enumerate(zip(enrolled, deleted, strict=True)):
        assert w["slot"] == d["slot"] == slot and w["freeze"] == freeze and w["absent_before"]
        assert w["settings"] == dict(cpu="1", memory="2Gi", boost=False, gen2=True, concurrency=1,
                                     max_instances=1, operator_profile=reg["profile"])
        for x, key in (("server", "server_sha256"), ("runtime", "runtime_bundle_sha256"), ("panel", "calibration_panel_sha256")):
            assert w["install"][x + "_sha256"] == reg[key]
        assert (d["name"], d["uid"], d["deleted_http"]) == (w["service"], w["uid"], 404)
        revision, = w["revisions"]
        assert d["revisions"] == [dict(revision, deleted_http=404)]
    controls = read(HERE.parents[2] / "python/aonohako/component_reference.json")["medians"]
    paths = defaultdict(list)
    rates, probes, bad = {}, {}, set()
    measurements = defaultdict(lambda: defaultdict(list))
    for i, row in enumerate(lines(folder / "http.jsonl.gz"), 1):
        phase, slot, route = row["phase"], row["slot"], row["path"]
        assert row["ordinal"] == i and slot in range(5) and (phase == "warmup" or phase in cases)
        assert route in ("/internal/worker-instance", "/internal/clock-probes", "/execute")
        paths[phase, slot].append(route)
        if row.get("transport_error") or row.get("response_instance") != identities[slot] or row.get("http_status") not in (200, 204):
            bad.add(phase)
            continue
        data = row.get("response_body", "").encode()
        assert digest(data) == row["response_sha256"]
        if route == "/internal/worker-instance":
            assert row["http_status"] == 204 and row["expected_instance"] is None
            continue
        assert row["expected_instance"] == identities[slot]
        if route == "/internal/clock-probes":
            p = json.loads(data)
            assert phase == "warmup" and p["runtime_profile"] == reg["profile"] and slot not in rates
            sc = _scales(controls, p["probes"], p["component_probes"])
            rates[slot] = (sc.user, sc.system)
            probes[slot] = p["probes"]
            continue
        c = cases[phase]
        assert row["request_sha256"] == c["request_sha256"] and row["stdin_sha256"] == c["input_sha256"]
        term = _terminal(BytesIO(data))
        if term["status"] != "Accepted" or not row.get("output_matches_oracle"):
            bad.add(phase)
            continue
        measurements[phase][slot].append(require_match(term, c))
    decisions = read(folder / "block-decisions.json")
    assert [d["case"] for d in decisions] == reg["case_order"]
    price = price_function()
    prices = {}
    disc = "/internal/worker-instance"
    for d in decisions:
        name = d["case"]
        if "warmup" in bad or name in bad or d["status"] != "Accepted":
            prices[name] = {}
            continue
        assert d["instances"] == identities and d["launches"] == 15 and d["restarts"] == 0
        models = defaultdict(list)
        for slot in range(5):
            assert paths["warmup", slot] == [disc, "/internal/clock-probes", disc]
            assert paths[name, slot] == [disc] + ["/execute"] * 3 + [disc]
            group = measurements[name][slot]
            assert len(group) == 3
            values = [price(a, rates[slot], Counter())[0] for a in group]
            for j, model in enumerate(("v2", "aligned")):
                models[model].append(median(v[j] for v in values) * Fraction(*reg["factor"]))
            models["raw"].append(median(a["wait_target_ns"] for a in group))
        amounts = {key: Fraction(sorted(v)[1]) for key, v in models.items()}
        assert amounts["v2"] == Fraction(*d["reference_cpu_ns"])
        if case_price is not None:
            amounts["primary"] = case_price(cases[name], measurements[name], rates, probes)
        elif completed_launches is not None:
            amounts["primary"] = completed_launches(measurements[name], rates)
        elif completed_price is None:
            amounts["primary"] = amounts["aligned"] + reg["offset_ns"]
        else:
            unscaled = [v / Fraction(*reg["factor"]) for v in models["aligned"]]
            amounts["primary"] = completed_price(models["raw"], unscaled)
        amounts["secondary_blend"] = (Fraction("0.8532305683527355") * amounts["aligned"] / Fraction(*reg["factor"])
                                      + Fraction("0.06754924158210673") * amounts["raw"] + Fraction("117451.82908177995"))
        prices[name] = amounts
    return prices


def summarize(rows, model):
    failed, missing, errors = [], [], []
    for name, r in rows.items():
        if not r["valid"] or model not in r["estimates"]:
            missing.append(name)
            continue
        e = Fraction(*r["estimates"][model]) / r["gce_ns"] - 1
        errors.append((abs(e), name))
        if abs(e) > BAND:
            failed.append(name)
    count = len(errors) - len(failed)
    return dict(passed=count, total=len(rows), qualifies=count == len(rows), misses=failed, unavailable=missing,
                worst_case=max(errors)[1] if errors else None,
                worst_absolute_pct=float(100 * max(errors)[0]) if errors else None)


def replay(root=HERE, *, freeze=FREEZE, registration_sha=HASH, completed_price=None, completed_launches=None, case_price=None):
    reg = read(root / "registration.json")
    assert digest((root / "registration.json").read_bytes()) == registration_sha
    assert digest((root / "request-manifest.json").read_bytes()) == reg["request_manifest_sha256"]
    assert digest((HERE / "artifacts.tar.gz").read_bytes()) == reg["artifacts_archive_sha256"]
    evidence = root / "evidence"
    for name, sha in read(evidence / "sha256.json").items():
        assert digest((evidence / name).read_bytes()) == sha
    cases = {r["case_id"]: r for r in read(root / "request-manifest.json")["cases"]}
    assert list(cases) == reg["case_order"] and len(cases) == len({c["input_sha256"] for c in cases.values()}) == 100
    assert sorted(Counter(c["problem"] for c in cases.values()).values()) == [5] * 20
    refs = pinned(reg, cases, home=evidence / "gce", freeze=freeze, registration_sha=registration_sha)
    prices = cloud(reg, cases, folder=evidence / "cloud", freeze=freeze,
                   completed_price=completed_price, completed_launches=completed_launches, case_price=case_price)
    results = {}
    for name, c in cases.items():
        samples = refs[name]
        valid = len(samples) == reg["gce_repeats"] and all(t is not None and t > 0 for t in samples)
        r = dict(language=c["language"], problem=c["problem"], valid=valid, gce_ns=median(samples) if valid else None,
                 gce_samples_ns=samples, estimates={k: v.as_integer_ratio() for k, v in prices[name].items()})
        if valid and "primary" in prices[name]:
            r["primary_error_pct"] = float(100 * (prices[name]["primary"] / r["gce_ns"] - 1))
        results[name] = r
    return dict(cases=results, summary={k: summarize(results, k) for k in ("primary", "aligned", "v2", "raw", "secondary_blend")})


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("replay requires standard Python assertions")
    print(json.dumps(replay(), indent=2, sort_keys=True, allow_nan=False))
