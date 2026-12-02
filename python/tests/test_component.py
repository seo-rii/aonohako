from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path
import sys
import unittest

PYTHON = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PYTHON))
from aonohako.component import ComponentFleetClock, PAGE_PRICE_NS, TARGET_MULTIPLIER
from aonohako.fleet import FleetUnavailable, InstanceChanged
from aonohako.threshold_vote import TimingUnavailable


REFERENCE = json.loads((PYTHON / "aonohako/component_reference.json").read_bytes())["medians"]


class Slot:
    def __init__(self, slot):
        self.slot = slot
        self.epoch = 0
        self.batches = 0
        self.runs = []
        self.edit = lambda result: None
        self.boot_edit = lambda totals, pairs: None

    def identity(self):
        return f"{self.slot}/{self.epoch}"

    def component_probes(self, instance, slot):
        assert instance == self.identity() and slot == self.slot
        self.batches += 1
        # Per-component scale equals 1/2 for user and 1/3 for system.
        parts = {k: [dict(user_ns=v["user_ns"] * 2, system_ns=v["system_ns"] * 3) for _ in range(3)]
                 for k, v in REFERENCE.items()}
        totals = {k: [p["user_ns"] + p["system_ns"] for p in rows] for k, rows in parts.items()}
        self.boot_edit(totals, parts)
        return totals, parts

    def execute(self, instance, payload, raw_ms):
        assert instance == self.identity() and payload["emit_logs"] is True
        self.runs.append(raw_ms)
        user = (5 + self.slot) * 2_000_000
        system = 18_000
        target = user + system - 12_000
        result = dict(status="Wrong Answer", verdict_source="stdout", exit_code=0, stdout="constant",
                      cpu_time_ns=target, cpu_accounting=dict(selected_source="wait_rusage", wait_target_ns=target,
                          wait_user_ns=user, wait_system_ns=system, wait_minor_faults=3, wait_max_rss_kb=4,
                          rusage_baseline_ns=12_000, rusage_baseline_user_ns=11_000, rusage_baseline_system_ns=1_000))
        self.edit(result)
        return result


class ComponentsTest(unittest.TestCase):
    def setUp(self):
        self.slots = [Slot(i) for i in range(5)]
        self.clock = ComponentFleetClock(self.slots, raw_watchdog_ms=200)
        self.body = {"emit_logs": False}

    def test_all_completions_include_exact_over_limit_time_and_keep_checker_result(self):
        original = deepcopy(self.body)
        estimate = Fraction(6_006_000) - PAGE_PRICE_NS
        for limit, status in [(7, "Wrong Answer"), (6, "Time Limit Exceeded")]:
            verdict = self.clock.judge(self.body, limit)
            self.assertEqual((verdict.status, verdict.reference_cpu_ns, verdict.launches), (status, estimate, 15))
        self.assertEqual(self.body, original)
        self.assertTrue(all(s.batches == 1 and s.runs == [200] * 6 for s in self.slots))

    def test_target_clock_subtracts_each_helper_component_and_prices_before_judging(self):
        expected = ((12_000_000 - 11_000) * Fraction(1, 2)
                    + (18_000 - 1_000) * Fraction(1, 3) - PAGE_PRICE_NS) * TARGET_MULTIPLIER
        for name, factor in [("component-target-v1", 1), ("component-target-v2", Fraction(39, 40))]:
            clock = ComponentFleetClock(self.slots, raw_watchdog_ms=200, clock=name)
            for limit, status in [(6, "Wrong Answer"), (5, "Time Limit Exceeded")]:
                with self.subTest(clock=name, limit=limit):
                    verdict = clock.judge(self.body, limit)
                    self.assertEqual((verdict.status, verdict.reference_cpu_ns, verdict.launches),
                                     (status, expected * factor, 15))
        with self.assertRaisesRegex(ValueError, "unknown component clock"):
            ComponentFleetClock(self.slots, raw_watchdog_ms=200, clock="target")

    def test_censored_inconsistent_or_incomplete_receipts_are_unavailable(self):
        for edit in (lambda r: r["cpu_accounting"].pop("wait_max_rss_kb"),
                     lambda r: r["cpu_accounting"].update(wait_minor_faults=False),
                     lambda r: r["cpu_accounting"].update(rusage_baseline_system_ns=2_000),
                     lambda r: r["cpu_accounting"].update(wait_user_ns=1_000,
                         wait_system_ns=r["cpu_time_ns"] + 11_000),
                     lambda r: r["cpu_accounting"].update(wait_user_ns=10),
                     lambda r: r.update(status="Time Limit Exceeded", reason="wall time limit exceeded"),
                     lambda r: r.update(status="Time Limit Exceeded", verdict_source="cpu_time",
                             reason="cpu time limit exceeded", cpu_time_ns=201_000_000,
                             cpu_accounting={"selected_source":"wait_rusage","wait_target_ns":201_000_000}),
                     lambda r: r.update(stdout_truncated=True),
                     lambda r: r.update(stdout="different"),
                     lambda r: r.update(status="Runtime Error")):
            self.slots[1].edit = edit
            with self.subTest(edit=edit), self.assertRaises(TimingUnavailable):
                self.clock.judge(self.body, 6)

    def test_target_watchdog_requires_a_strict_fleet_lower_bound(self):
        def cutoff(result, user):
            audit = result["cpu_accounting"]
            audit.update(wait_user_ns=user + audit["rusage_baseline_user_ns"],
                         wait_system_ns=201_000_000 - user + audit["rusage_baseline_system_ns"],
                         wait_target_ns=201_000_000)
            result.update(status="Time Limit Exceeded", verdict_source="cpu_time",
                          reason="cpu time limit exceeded", cpu_time_ns=201_000_000)

        for parallel in (False, True):
            clock = ComponentFleetClock(self.slots, raw_watchdog_ms=200, parallel_workers=parallel,
                                        clock="component-target-v1")
            for slot in self.slots:
                slot.edit = lambda r: cutoff(r, 200_000_000)
            self.slots[0].edit = lambda r: cutoff(r, 0)
            verdict = clock.judge(self.body, 90)
            self.assertEqual((verdict.status, verdict.reference_cpu_ns, verdict.launches),
                             ("Time Limit Exceeded", None, 15))
            self.assertEqual(verdict.reference_cpu_lower_bound_ns, 100_000_000 * TARGET_MULTIPLIER)
            adjusted = ComponentFleetClock(self.slots, raw_watchdog_ms=200, parallel_workers=parallel,
                                          clock="component-target-v2")
            adjusted_bound = adjusted.judge(self.body, 90)
            self.assertEqual(adjusted_bound.reference_cpu_lower_bound_ns,
                             verdict.reference_cpu_lower_bound_ns * Fraction(39, 40))
            self.assertIsNone(adjusted_bound.reference_cpu_ns)
            self.assertEqual(clock.judge(self.body, 94).status, "Time Limit Exceeded")
            with self.assertRaisesRegex(TimingUnavailable, "lower bound"):
                adjusted.judge(self.body, 94)
            self.slots[1].edit = lambda r: cutoff(r, 0)
            with self.assertRaisesRegex(TimingUnavailable, "lower bound"):
                clock.judge(self.body, 90)
            # A single cutoff can coexist with four exact medians. Below the
            # common limit the unfinished run cannot establish an AC or WA.
            for slot in self.slots[1:]:
                slot.edit = lambda r: None
            with self.assertRaisesRegex(TimingUnavailable, "lower bound"):
                clock.judge(self.body, 90)
            mixed = clock.judge(self.body, 1)
            self.assertEqual((mixed.status, mixed.reference_cpu_ns), ("Time Limit Exceeded", None))
            self.assertGreater(mixed.reference_cpu_lower_bound_ns, 1_000_000)

    def test_target_watchdog_rejects_bound_equal_to_limit(self):
        from aonohako.component import ComponentScales
        from aonohako.threshold_vote import BoundResult
        scale = ComponentScales(1 / TARGET_MULTIPLIER, Fraction(1))
        clock = ComponentFleetClock(self.slots, raw_watchdog_ms=200, clock="component-target-v1")

        def launch(request):
            audit = dict(selected_source="wait_rusage", wait_target_ns=201_000_000,
                         wait_user_ns=1_000_000, wait_system_ns=200_000_000, rusage_baseline_ns=0,
                         rusage_baseline_user_ns=0, rusage_baseline_system_ns=0,
                         wait_minor_faults=1, wait_max_rss_kb=4)
            return BoundResult(request, dict(status="Time Limit Exceeded", verdict_source="cpu_time",
                                             reason="cpu time limit exceeded", cpu_time_ns=201_000_000,
                                             cpu_accounting=audit))

        with self.assertRaisesRegex(TimingUnavailable, "lower bound"):
            clock._decide([scale] * 5, 1, launch, True)

    def test_zero_fields_equality_and_positive_component_control_medians(self):
        def zero_sample(totals, parts):
            key = next(iter(parts))
            parts[key][0] = dict(user_ns=totals[key][0], system_ns=0)

        def no_pages(r):
            a = r["cpu_accounting"]
            r["cpu_time_ns"] = a["wait_target_ns"] = a["wait_user_ns"]
            a.update(wait_system_ns=0, wait_minor_faults=0, wait_max_rss_kb=0, rusage_baseline_ns=0,
                     rusage_baseline_system_ns=0, rusage_baseline_user_ns=0)

        for slot in self.slots:
            slot.boot_edit = zero_sample
            slot.edit = no_pages
        verdict = self.clock.judge(self.body, 6)
        self.assertEqual((verdict.reference_cpu_ns, verdict.within_limit), (6_000_000, True))
        for flip in ("zero", "total", "short", "missing"):
            def invalid(totals, parts):
                k = next(iter(parts))
                if flip == "zero":
                    for name in list(parts)[:12]:
                        for i in range(2):
                            parts[name][i] = dict(user_ns=totals[name][i], system_ns=0)
                elif flip == "total":
                    totals[k][0] += 1
                elif flip == "short":
                    parts[k].pop()
                else:
                    del parts[k]

            self.slots[0].boot_edit = invalid
            self.slots[0].epoch += 1
            with self.subTest(flip=flip), self.assertRaises(FleetUnavailable):
                self.clock.judge(self.body, 6)

    def test_zero_control_medians_keep_their_rank_in_the_24_ratios(self):
        from aonohako.component import _scales

        reference = {str(i): dict(user_ns=100, system_ns=100 * i) for i in range(1, 25)}
        for zeros, expected in [(1, Fraction(27, 2)), (11, Fraction(47, 2)), (12, None)]:
            parts = {k: [dict(user_ns=100, system_ns=0 if int(k) <= zeros else 100)] * 3
                     for k in reference}
            totals = {k: [p["user_ns"] + p["system_ns"] for p in values] for k, values in parts.items()}
            with self.subTest(zeros=zeros):
                if expected is None:
                    with self.assertRaisesRegex(FleetUnavailable, "median component scale is unbounded"):
                        _scales(reference, totals, parts)
                else:
                    scales = _scales(reference, totals, parts)
                    self.assertEqual((scales.user, scales.system), (Fraction(1), expected))

    def test_replacement_discards_old_attempt_and_refreshes_only_changed_slot(self):
        def change(result):
            self.slots[1].edit = lambda _: None
            self.slots[1].epoch += 1
            raise InstanceChanged("new worker")

        self.slots[1].edit = change
        verdict = self.clock.judge(self.body, 6)
        self.assertEqual((verdict.launches, verdict.restarts), (18, 1))
        self.assertEqual([s.batches for s in self.slots], [1, 2, 1, 1, 1])

    def test_requires_separate_supported_guard(self):
        for duration in (0, True, 600_001):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                ComponentFleetClock(self.slots, raw_watchdog_ms=duration)
        with self.assertRaises(ValueError):
            self.clock.judge(self.body, 200)
        self.assertTrue(all(s.batches == 0 for s in self.slots))


if __name__ == "__main__":
    unittest.main()
