"""Experimental completed-time clock for five standard-v1 worker processes."""
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
from threading import Event

from .fleet import FleetUnavailable, InstanceChanged, _BoundFleet
from .threshold_vote import BoundResult, MAX_RAW_LIMIT_MS, RunRequest, TimingDecision, TimingUnavailable, completed_cpu_ns


REFERENCE_SHA256 = "04f032c5bfc667b4a39354afc127634d036326e9aafa0e90167eaadcc793b218"
PAGE_PRICE_NS = Fraction(13_852_773, 9_344)
# Exact target-only minimax fit registered in the component-target-baseline study.
TARGET_MULTIPLIER = Fraction(226406048977406677027924363695616000,
                             237182194276498343776826736987987937)
TARGET_MULTIPLIERS = {
    "component-target-v1": TARGET_MULTIPLIER,
    "component-target-v2": TARGET_MULTIPLIER * Fraction(39, 40),
}
STARTUP_CLOCK = "component-startup-v1"
SUSTAINED_CLOCK = "component-sustained-v1"
STARTUP_CLOCKS = (STARTUP_CLOCK, SUSTAINED_CLOCK)
SUSTAINED_TRANSITION_NS = 250_000_000
# Ordinary Milan medians for the short walk and rank controls, registered with the price.
STARTUP_REFERENCE_NS = {"beam": 169_562_000, "js": 22_935_000, "jvm": 32_903_500, "pypy": 30_568_000}
STARTUP_RUNTIME = {"ERLANG": "beam", "JAVASCRIPT": "js", "JAVA21": "jvm", "PYPY3": "pypy",
                   "CPP20": None, "RUST2024": None}
COMPONENT_CLOCKS = ("component-v1", *TARGET_MULTIPLIERS, *STARTUP_CLOCKS)


@dataclass(frozen=True)
class ComponentScales:
    user: Fraction
    system: Fraction


@dataclass(frozen=True)
class _StartupCalibration(ComponentScales):
    boot_ns: dict[str, Fraction]


@dataclass(frozen=True)
class ComponentVerdict:
    status: str
    within_limit: bool
    launches: int
    restarts: int
    instances: tuple[str, ...]
    scales: tuple[ComponentScales, ...]
    reference_cpu_ns: Fraction | None
    reference_cpu_lower_bound_ns: Fraction | None = None


def _scales(reference, totals, components):
    if (not isinstance(totals, Mapping) or not isinstance(components, Mapping)
            or set(totals) != set(reference) or set(components) != set(reference)):
        raise FleetUnavailable("component calibration requires all 24 fixed probe IDs")
    ratios = {"user_ns": [], "system_ns": []}
    for name, expected in reference.items():
        values, pairs = totals[name], components[name]
        if not isinstance(values, list) or not isinstance(pairs, list) or len(values) != 3 or len(pairs) != 3:
            raise FleetUnavailable(f"expected three aligned observations for {name}")
        for total, pair in zip(values, pairs):
            if (type(total) is not int or total <= 0 or not isinstance(pair, Mapping)
                    or any(type(pair.get(k)) is not int or pair[k] < 0 for k in ratios)
                    or pair["user_ns"] + pair["system_ns"] != total):
                raise FleetUnavailable(f"invalid CPU components for {name}")
        for key in ratios:
            denominator = median([row[key] for row in pairs])
            # A positive reference divided by a measured zero sorts after
            # every finite ratio. Keep its position in the full control set.
            if denominator > 0:
                ratios[key].append(Fraction(expected[key], denominator))
    tail = len(reference) // 2
    head = (len(reference) - 1) // 2
    if any(len(values) <= tail for values in ratios.values()):
        raise FleetUnavailable("a median component scale is unbounded by the 24 controls")
    user, system = (median(sorted(ratios[key])[head:tail + 1]) for key in ("user_ns", "system_ns"))
    return ComponentScales(user, system)


@dataclass(frozen=True)
class _Measurement:
    adjusted: Fraction
    raw: int
    user: int
    memory: Fraction
    cutoff: BoundResult | None


def _price(request, receipt, scale, clock):
    censored = completed_cpu_ns(request, receipt, Fraction(1)) is None
    if censored and clock in ("component-v1", *STARTUP_CLOCKS):
        raise TimingUnavailable("the native watchdog censored the component observation", receipt)
    audit = receipt.result["cpu_accounting"]
    keys = ("wait_user_ns", "wait_system_ns", "wait_minor_faults", "wait_max_rss_kb",
            "rusage_baseline_ns", "rusage_baseline_user_ns", "rusage_baseline_system_ns")
    if any(type(audit.get(key)) is not int or audit[key] < 0 for key in keys):
        raise TimingUnavailable("missing or invalid raw standard-worker wait4 counters", receipt)
    user, system = audit["wait_user_ns"], audit["wait_system_ns"]
    baseline = audit["rusage_baseline_ns"]
    pre_user, pre_system = audit["rusage_baseline_user_ns"], audit["rusage_baseline_system_ns"]
    if (pre_user > user or pre_system > system or pre_user + pre_system != baseline
            or user + system - baseline != audit["wait_target_ns"]):
        raise TimingUnavailable("inconsistent helper baseline and target CPU accounting", receipt)
    if clock != "component-v1":
        user -= pre_user
        system -= pre_system
    if censored:
        # Target user CPU can only increase. The remaining system contribution
        # is always nonnegative, even if later allocations consume more credit.
        return _Measurement(scale.user * user, audit["wait_target_ns"], user, 0, receipt)
    faults = audit["wait_minor_faults"]
    rss = audit["wait_max_rss_kb"]
    memory = 0
    if clock in STARTUP_CLOCKS:
        before, target = audit.get("minor_faults_baseline"), audit.get("wait_target_minor_faults")
        if (type(before) is not int or before < 0 or type(target) is not int or target < 0
                or before + target != faults):
            raise TimingUnavailable("inconsistent target minor-fault accounting", receipt)
        faults = target
        # A short-lived submission may exit before the RSS sampler's first observation.
        anon = audit.get("sampled_anon_rss_peak_kb", 0)
        if type(anon) is not int or anon < 0 or (anon and rss == 0):
            raise TimingUnavailable("invalid sampled anonymous memory accounting", receipt)
        if rss:
            memory = audit["wait_target_ns"] * Fraction(min(anon, rss), rss)
    pages = min(faults, Fraction(rss, 4))
    adjusted = scale.user * user + max(0, scale.system * system - PAGE_PRICE_NS * pages)
    return _Measurement(adjusted, audit["wait_target_ns"], user, memory, None)


def _startup_estimate(workers, profile, runtime, raw):
    adjusted = sorted(row.adjusted for row in workers)
    memory = sorted(row.memory for row in workers)
    weighted = 470_385 * adjusted[1] + 337_356 * adjusted[2] + 97_334 * memory[1]
    base = Fraction(weighted, 1_000_000) + 415_278
    if runtime is None:
        return base
    boot = sorted(worker.boot_ns[runtime] for worker in profile)[1]
    share = Fraction(min(1, Fraction(boot, raw)), 2)
    reference = min(1, Fraction(raw, boot)) * STARTUP_REFERENCE_NS[runtime]
    return (1 - share) * base + Fraction(reference, 2)


class ComponentFleetClock(_BoundFleet):
    """Use all three completed stdout results on each of the five worker slots."""

    def __init__(self, workers, *, raw_watchdog_ms, max_restarts=2, parallel_workers=False, clock="component-v1"):
        super().__init__(workers, max_restarts)
        if type(raw_watchdog_ms) is not int or not 0 < raw_watchdog_ms <= MAX_RAW_LIMIT_MS:
            raise ValueError(f"raw_watchdog_ms must be an integer in 1..{MAX_RAW_LIMIT_MS}")
        if type(parallel_workers) is not bool:
            raise ValueError("parallel_workers must be a boolean")
        if clock not in COMPONENT_CLOCKS:
            raise ValueError(f"unknown component clock {clock!r}")
        self._clock = clock
        self._watchdog_ms = raw_watchdog_ms
        self._parallel_workers = parallel_workers
        raw = Path(__file__).with_name("component_reference.json").read_bytes()
        if sha256(raw).hexdigest() != REFERENCE_SHA256:
            raise FleetUnavailable("component control export differs from the fixed Milan reference")
        self._reference = json.loads(raw)["medians"]

    def _payload(self, submission, limit_ms):
        if self._watchdog_ms <= limit_ms:
            raise ValueError("the raw watchdog must exceed the common time threshold")
        # Output is needed internally for agreement, including when display logs are disabled.
        payload = super()._payload(submission, limit_ms)
        if self._clock in STARTUP_CLOCKS:
            lang = payload.get("lang") if isinstance(payload, Mapping) else None
            if not isinstance(lang, str) or lang not in STARTUP_RUNTIME:
                raise FleetUnavailable(f"unsupported submission language for {self._clock}: {lang!r}")
        payload["emit_logs"] = True
        return payload

    def _calibrate(self, slot, instance):
        totals, components = self._workers[slot].component_probes(instance, slot)
        scales = _scales(self._reference, totals, components)
        if self._clock not in STARTUP_CLOCKS:
            return scales
        # _scales has verified all 24 controls and all three aligned positive totals.
        boot = {runtime: Fraction(median(totals[f"{runtime}-walk-short"])
                                  + median(totals[f"{runtime}-rank-short"]), 2)
                for runtime in STARTUP_REFERENCE_NS}
        return _StartupCalibration(scales.user, scales.system, boot)

    def _decide(self, profile, limit_ms, launch, report_time, submission=None):
        stop = Event()

        def measure(slot, scale):
            samples = []
            try:
                for rep in range(3):
                    if stop.is_set():
                        return None
                    request = RunRequest(slot, rep, self._watchdog_ms)
                    samples.append(_price(request, launch(request), scale, self._clock))
            except Exception:
                stop.set()
                raise
            return _Measurement(median(row.adjusted for row in samples), median(row.raw for row in samples),
                                median(row.user for row in samples), median(row.memory for row in samples),
                                next((row.cutoff for row in samples if row.cutoff is not None), None))

        if self._parallel_workers:
            with ThreadPoolExecutor(max_workers=len(profile)) as pool:
                futures = [pool.submit(measure, slot, scale) for slot, scale in enumerate(profile)]
            # All requests from the old attempt have finished before a retry.
            # An instance change invalidates even an error from another slot.
            errors = [future.exception() for future in futures]
            changed = next((error for error in errors if isinstance(error, InstanceChanged)), None)
            if changed is not None:
                raise changed
            workers = [future.result() for future in futures]
        else:
            workers = [measure(slot, scale) for slot, scale in enumerate(profile)]
        if self._clock in STARTUP_CLOCKS:
            raw = sorted(row.raw for row in workers)[1]
            estimate = _startup_estimate(workers, profile, STARTUP_RUNTIME[submission["lang"]], raw)
            if self._clock == SUSTAINED_CLOCK:
                user = sorted(row.user for row in workers)[1]
                scaled = sorted(row.user * scale.user for row, scale in zip(workers, profile, strict=True))[1]
                # Take independent worker ranks after applying each worker's control scale.
                # System-heavy runs retain their startup price. User-heavy runs approach scaled user CPU.
                share = min(1, max(0, 5 * (Fraction(user, raw) - Fraction(1, 2))))
                duration = Fraction(raw ** 2, raw ** 2 + SUSTAINED_TRANSITION_NS ** 2)
                estimate += duration * share * (scaled - estimate)
        else:
            adjusted = sorted(row.adjusted for row in workers)
            estimate = adjusted[1] * TARGET_MULTIPLIERS.get(self._clock, 1)
        within_limit = estimate <= limit_ms * 1_000_000
        first_cutoff = next((row.cutoff for row in workers if row.cutoff is not None), None)
        if first_cutoff is not None:
            if within_limit:
                raise TimingUnavailable("target CPU lower bound does not prove the common limit was exceeded",
                                        first_cutoff)
            return TimingDecision(False, 15, reference_cpu_lower_bound_ns=estimate)
        return TimingDecision(within_limit, 15, estimate)

    def _verdict(self, status, decision, launches, attempt, instances, profile):
        scales = tuple(ComponentScales(p.user, p.system) for p in profile)
        return ComponentVerdict(status, decision.within_limit, launches, attempt, instances, scales,
                                decision.reference_cpu_ns, decision.reference_cpu_lower_bound_ns)
