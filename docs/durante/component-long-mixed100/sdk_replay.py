"""Replay real standard-worker HTTP receipts through the public sustained-clock SDK."""

import argparse
from collections import Counter, defaultdict
from fractions import Fraction
import gzip
from hashlib import sha256
import importlib.util
from io import BytesIO
from itertools import groupby
import json
import lzma
from pathlib import Path
from statistics import median
import sys


def read(path):
    return json.loads(path.read_bytes())


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def load_formula(path):
    spec = importlib.util.spec_from_file_location(path.parent.name.replace("-", "_"), path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def controls(calibration, reference):
    totals, pairs = calibration["probes"], calibration["component_probes"]
    require(set(totals) == set(pairs) == set(reference) and len(reference) == 24, "different controls")
    rates = []
    for component in ("user_ns", "system_ns"):
        values = []
        for name in sorted(reference):
            require(len(totals[name]) == len(pairs[name]) == 3, "expected three control samples")
            for t, sample in zip(totals[name], pairs[name], strict=True):
                require(t > 0 and sample["user_ns"] + sample["system_ns"] == t, "unaligned control samples")
            denom = median(row[component] for row in pairs[name])
            if denom:
                values.append(Fraction(reference[name][component], denom))
        # A zero denominator is positive infinity in this 24-item ordering.
        values.sort()
        require(len(values) >= 13, "unbounded calibration")
        rates.append((values[11] + values[12]) / 2)
    return rates


def independent(results, calibrations, reference, language, startup, sustained):
    audits = {}
    raw, adjusted, memory = [], [], []
    rates = {}
    for slot, repetitions in enumerate(results):
        scale_u, scale_s = controls(calibrations[slot], reference)
        rates[slot] = scale_u
        blocks = audits[slot] = [r["cpu_accounting"] for r in repetitions]
        raw.append(median(a["wait_target_ns"] for a in blocks))
        times, rss_share = [], []
        for a in blocks:
            u = a["wait_user_ns"] - a["rusage_baseline_user_ns"]
            s = a["wait_system_ns"] - a["rusage_baseline_system_ns"]
            rss = a["wait_max_rss_kb"]
            anon = a.get("sampled_anon_rss_peak_kb", 0)
            faults = a["wait_target_minor_faults"]
            require(min(u, s, rss, anon, faults) >= 0 and u + s == a["wait_target_ns"]
                    and faults + a["minor_faults_baseline"] == a["wait_minor_faults"], "invalid accounting")
            credit = Fraction(13_852_773, 9_344) * min(faults, Fraction(rss, 4))
            times.append(scale_u * u + max(0, scale_s * s - credit))
            rss_share.append(Fraction((u + s) * min(rss, anon), rss) if rss else 0)
        adjusted.append(median(times))
        memory.append(median(rss_share))
    runtime = startup.RUNTIME[language]
    probes = {i: cal["probes"] for i, cal in enumerate(calibrations)}
    boot = startup.observed_boot(probes, runtime) if runtime else None
    raw_second = sorted(raw)[1]
    a2, a3 = sorted(adjusted)[1:3]
    base = startup.price(raw_second, a2, a3, sorted(memory)[1], language, boot)
    return base, sustained.price(base, raw_second, audits, rates)


class ArchivedWorker:
    """Feed each real HTTP execution back to its SDK slot in recorded order."""

    def __init__(self, slot, nonce):
        self.slot = slot
        self.nonce = nonce
        self.calibration = None
        self.responses = []
        self.used = 0
        self.body = None

    def identity(self):
        return self.nonce

    def component_probes(self, expected, slot):
        require(expected == self.nonce and slot == self.slot, "different calibrated worker")
        return self.calibration["probes"], self.calibration["component_probes"]

    def execute(self, expected, submission, raw_limit_ms):
        require(expected == self.nonce and len(self.responses) > self.used, "unbound SDK launch")
        actual = dict(submission, limits=dict(submission["limits"], time_ms=raw_limit_ms))
        require(actual == self.body, "public SDK issued a different request")
        self.used += 1
        return self.responses[self.used - 1]


def http_records(folder):
    present = [p for p in (folder / "http.jsonl.xz", folder / "http.jsonl.gz") if p.is_file()]
    require(len(present) == 1, "expected exactly one final Cloud HTTP archive")
    path, = present
    opener = lzma.open if path.suffix == ".xz" else gzip.open
    with opener(path, "rb") as source:
        for i, line in enumerate(source, 1):
            row = json.loads(line)
            require(row["ordinal"] == i, "discontinuous HTTP capture")
            yield row


def verdict_boundaries(clock, workers, body, checker, price, startup_price, pinned_price, raw_limit):
    # Each call simulates a separate ordinary judge decision over the same fifteen HTTP responses.
    labels = defaultdict(list)
    for kind, value in (("sustained", price), ("live_startup", startup_price), ("pinned", pinned_price)):
        if value is None:
            continue
        ms = Fraction(value, 1_000_000)
        lower, upper = ms.numerator // ms.denominator, -(-ms.numerator // ms.denominator)
        for pos, limit in (("floor", lower), ("ceil", upper)):
            if 0 < limit < raw_limit:
                labels[limit].append(kind + "_" + pos)
        if kind == "sustained" and lower == upper and 1 < lower <= raw_limit:
            labels[lower - 1].append("sustained_strictly_below")
    trials = []
    for limit, reasons in sorted(labels.items()):
        for worker in workers:
            worker.used = 0
        payload = dict(body, limits=dict(body["limits"], time_ms=limit))
        result = clock.judge(payload, limit, report_time=True)
        accepted_time = price <= limit * 1_000_000
        require(result.reference_cpu_ns == price and result.within_limit == accepted_time
                and result.status == (checker if accepted_time else "Time Limit Exceeded")
                and result.launches == 15 and result.restarts == 0 and all(w.used == 3 for w in workers)
                and result.reference_cpu_lower_bound_ns is None, "wrong SDK boundary verdict")
        trials.append(dict(limit_ms=limit, from_prices=reasons, status=result.status,
                           within_limit=result.within_limit, sdk_launches=result.launches))
    return trials


def replay(study, requests, sdk_root, formulas, cloud, pinned_results=None):
    sys.path.insert(0, str(sdk_root / "python"))
    from aonohako.component import ComponentFleetClock
    from aonohako.http_fleet import _terminal
    from aonohako.threshold_vote import TimingUnavailable

    reg = read(study / "registration.json")
    manifest = (study / "request-manifest.json").read_bytes()
    require(sha256(manifest).hexdigest() == reg["request_manifest_sha256"]
            and manifest == (requests / "manifest.json").read_bytes(), "different request manifest")
    meta = {r["case_id"]: r for r in json.loads(manifest)["cases"]}
    require(list(meta) == reg["case_order"], "different request order")
    enrollment = sorted(read(cloud / "enrollment.json"), key=lambda r: r["slot"])
    workers = [ArchivedWorker(i, r["instance"]) for i, r in enumerate(enrollment)]
    require([w["slot"] for w in enrollment] == list(range(5))
            and len({w.nonce for w in workers}) == 5, "invalid enrollment")
    raw_limit, common_limit = reg["raw_watchdog_ms"], reg["accepted_limit_ms"]
    clock = ComponentFleetClock(workers, raw_watchdog_ms=raw_limit, parallel_workers=False,
                                clock="component-sustained-v1")
    reference = read(sdk_root / "python/aonohako/component_reference.json")["medians"]
    startup = load_formula(formulas / "component-corpus100-startup/price.py")
    sustained = load_formula(formulas / "component-long-mixed100/price.py")
    blocks = {r["case"]: r for r in read(cloud / "block-decisions.json")}
    require(set(blocks) == set(meta), "missing recorded live decision")

    pinned = read(pinned_results)["cases"] if pinned_results else {}
    if pinned_results:
        require(set(pinned) == set(meta), "different pinned case set")
    cases = {}
    for name, group in groupby(http_records(cloud), key=lambda r: r["phase"]):
        require(name in meta and name not in cases, "unknown or noncontiguous case")
        row = meta[name]
        wire = gzip.decompress((requests / (name + ".json.gz")).read_bytes())
        require(sha256(wire).hexdigest() == row["request_sha256"], "different original HTTP request")
        raw_body = json.loads(wire)
        require(raw_body["lang"] == row["language"] and raw_body["limits"]["time_ms"] == raw_limit,
                "different native runtime or watchdog")
        nominal = dict(raw_body, limits=dict(raw_body["limits"], time_ms=common_limit))
        for worker in workers:
            worker.responses = []
            worker.used = 0
            worker.body = raw_body
        attempts = 0
        reps = Counter()
        failed = False
        for event in group:
            slot, route = event["slot"], event["path"]
            require(slot in range(5), "invalid worker slot")
            w = workers[slot]
            if route == "/execute":
                require(event["rep"] == reps[slot], "duplicate or missing execution ordinal")
                reps[slot] += 1
                attempts += 1
            if event.get("transport_error") or event.get("http_status") not in (200, 204):
                failed = True
                continue
            raw = event.get("response_body", "").encode()
            require(sha256(raw).hexdigest() == event["response_sha256"]
                    and event["response_instance"] == w.nonce, "unbound HTTP response")
            if route == "/internal/worker-instance":
                require(event["http_status"] == 204 and event["expected_instance"] is None, "invalid discovery")
                continue
            require(event["expected_instance"] == w.nonce and event["http_status"] == 200, "unbound guard")
            if route == "/internal/clock-probes":
                require(w.calibration is None and name == reg["case_order"][0], "duplicate calibration")
                w.calibration = json.loads(raw)
                require(w.calibration["runtime_profile"] == reg["profile"], "different runtime profile")
                continue
            require(route == "/execute" and event["request_sha256"] == row["request_sha256"]
                    and event["stdin_sha256"] == row["input_sha256"]
                    and event["expected_stdout_sha256"] == row["expected_sha256"]
                    and event["raw_limit_ms"] == raw_limit, "unbound ordinary execution")
            result = _terminal(BytesIO(raw))
            if result.get("status") == "Accepted":
                require(sha256(result.get("stdout", "").encode()).hexdigest() == row["expected_sha256"],
                        "accepted response has different stdout from the exact oracle")
            w.responses.append(result)
        verdict = {"http_executions": attempts, "reference_cpu_ns": None, "sdk_launches": 0, "status": "Unavailable"}
        cases[name] = verdict
        if failed or any(w.calibration is None or len(w.responses) != 3 for w in workers):
            verdict["reason"] = "incomplete Cloud HTTP receipt set"
            continue
        try:
            result = clock.judge(nominal, common_limit, report_time=True)
        except TimingUnavailable as exc:
            verdict.update(reason=str(exc), sdk_launches=sum(w.used for w in workers))
            continue
        require(all(w.used == 3 for w in workers) and result.launches == 15 and result.restarts == 0
                and result.reference_cpu_lower_bound_ns is None, "incomplete SDK measurement")
        base, expected = independent([w.responses for w in workers], [w.calibration for w in workers],
                                     reference, row["language"], startup, sustained)
        live = blocks[name]
        require(live["instances"] == [w.nonce for w in workers] and live["launches"] == attempts == 15
                and live["reference_cpu_ns"] == list(base.as_integer_ratio()), "startup replay disagrees with live SDK")
        checker = workers[0].responses[0]["status"]
        wanted_status = checker if expected <= common_limit * 1_000_000 else "Time Limit Exceeded"
        require(result.reference_cpu_ns == expected and result.status == wanted_status, "sustained price or verdict differs")
        verdict.update(reference_cpu_ns=list(expected.as_integer_ratio()), sdk_launches=result.launches, status=result.status,
                       live_startup_ns=list(base.as_integer_ratio()), stdout_verdict=checker,
                       boundary_replays=verdict_boundaries(clock, workers, raw_body, checker, expected, base,
                                                           pinned.get(name, {}).get("gce_median_ns"), raw_limit))
    require(list(cases) == reg["case_order"], "missing archived judging block")
    return {"clock": "component-sustained-v1", "mode": "offline_http_replay", "cases": cases,
            "exact_prices": sum(r["reference_cpu_ns"] is not None for r in cases.values()),
            "http_executions": sum(r["http_executions"] for r in cases.values())}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("study", type=Path)
    ap.add_argument("requests", type=Path, help="registered ordinary request files from packet.py")
    ap.add_argument("--sdk-root", type=Path, help="SDK checkout containing python/aonohako")
    ap.add_argument("--formulas", type=Path, help="docs/durante directory containing the two registered prices")
    ap.add_argument("--cloud", type=Path, help="finalized HTTP evidence directory, default study/evidence/cloud")
    ap.add_argument("--pinned-results", type=Path, help="also exercise thresholds around each GCE median from study results.json")
    args = ap.parse_args()
    study = args.study.resolve()
    result = replay(study, args.requests.resolve(), (args.sdk_root or study.parents[2]).resolve(),
                    (args.formulas or study.parent).resolve(), (args.cloud or study / "evidence/cloud").resolve(), args.pinned_results)
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
