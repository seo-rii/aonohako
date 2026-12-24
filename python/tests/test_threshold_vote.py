from fractions import Fraction
from itertools import product
from statistics import median
import unittest

from aonohako.clock_model import Calibration
from aonohako.threshold_vote import BoundResult, RunRequest, TimingUnavailable, completed_cpu_ns, decide


MS = 1_000_000


def launch_samples(samples):
    def launch(request):
        cpu = samples[request.slot][request.repetition]
        cutoff = request.raw_limit_ms * MS
        if cpu is None or cpu > cutoff:
            cpu = cutoff + 1
            result = dict(status="Time Limit Exceeded", verdict_source="cpu_time", reason="cpu time limit exceeded")
        else:
            result = dict(status="Accepted", verdict_source="stdout", exit_code=0)
        result.update(cpu_time_ns=cpu, cpu_accounting=dict(selected_source="wait_rusage", wait_target_ns=cpu))
        return BoundResult(request, result)
    return launch


UNIT = [Calibration(slot, Fraction(1), Fraction(1)) for slot in range(5)]


class CompletedWaitAccountingTests(unittest.TestCase):
    @staticmethod
    def result(wait_ns=102_000, extra_ns=344, process_baseline=3_600):
        peak = wait_ns + extra_ns
        return dict(status="Accepted", verdict_source="stdout", exit_code=0, cpu_time_ns=peak,
                    cpu_accounting=dict(selected_source="process_clock", process_clock_peak_ns=peak,
                                        process_clock_baseline_ns=process_baseline, rusage_baseline_ns=3_000,
                                        rusage_baseline_user_ns=1_000, rusage_baseline_system_ns=2_000,
                                        wait_user_ns=wait_ns + 1_000, wait_system_ns=2_000, wait_target_ns=wait_ns))

    def measure(self, result):
        request = RunRequest(0, 0, 1)
        return completed_cpu_ns(request, BoundResult(request, result), Fraction(1))

    def test_stdout_completion_votes_with_final_wait_time(self):
        for status in ("Accepted", "Wrong Answer"):
            result = self.result()
            result["status"] = status
            decision = decide(UNIT, 102_000, lambda r: BoundResult(r, result),
                              selection="enrolled", report_time=True)
            self.assertTrue(decision.within_limit)
            self.assertEqual(decision.reference_cpu_ns, 102_000)

    def test_fractional_user_and_system_microseconds_with_separate_baselines(self):
        # Two timeval components can each omit 999 ns. Time spent between
        # the helper baseline and the process clock baseline uses that margin.
        for baseline, extra in ((3_000, 0), (3_000, 1_998), (3_600, 1_398), (4_500, 498)):
            with self.subTest(baseline=baseline, extra=extra):
                self.assertEqual(self.measure(self.result(process_baseline=baseline, extra_ns=extra)), 102_000)
        for baseline, extra in ((3_000, 1_999), (3_600, 1_399), (4_500, 499), (2_999, 0), (3_000, -1)):
            with self.subTest(baseline=baseline, extra=extra), self.assertRaises(TimingUnavailable):
                self.measure(self.result(process_baseline=baseline, extra_ns=extra))

    def test_overlap_requires_complete_matching_integer_counters(self):
        original = self.result()["cpu_accounting"]
        for key in original:
            result = self.result()
            del result["cpu_accounting"][key]
            with self.subTest(missing=key), self.assertRaises(TimingUnavailable):
                self.measure(result)
        for key, value in (("selected_source", "cgroup"), ("process_clock_peak_ns", 102_343),
                           ("process_clock_baseline_ns", True), ("rusage_baseline_system_ns", 3_000),
                           ("rusage_baseline_user_ns", -1), ("wait_target_ns", 101_000),
                           ("wait_user_ns", 103_001), ("wait_system_ns", False)):
            result = self.result()
            result["cpu_accounting"][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(TimingUnavailable):
                self.measure(result)
        for user, system in ((104_000, 1_000), (102_999, 2_001)):
            # These pairs still sum to the reported target plus its baseline.
            result = self.result()
            result["cpu_accounting"].update(wait_user_ns=user, wait_system_ns=system)
            with self.subTest(user=user, system=system), self.assertRaises(TimingUnavailable):
                self.measure(result)

    def test_rounding_cannot_change_a_verdict_or_cross_the_public_watchdog(self):
        for changes in (dict(status="Time Limit Exceeded", verdict_source="cpu_time", reason="cpu time limit exceeded"),
                        dict(status="Runtime Error"), dict(status="Memory Limit Exceeded"),
                        dict(verdict_source="exit_code"), dict(exit_code=1), dict(stdout_truncated=True),
                        dict(stderr_truncated=True), dict(cpu_time_normalization={}), dict(work_measurement={})):
            result = self.result(wait_ns=MS + 1_000 if changes.get("status") == "Time Limit Exceeded" else 102_000)
            result.update(changes)
            with self.subTest(fields=changes), self.assertRaises(TimingUnavailable):
                self.measure(result)
        with self.assertRaises(TimingUnavailable):
            self.measure(self.result(wait_ns=MS, extra_ns=1))


class WorkerRankTests(unittest.TestCase):
    def test_asymmetric_quorum_and_default_median(self):
        for bits in product((False, True), repeat=5):
            # Move each dissenting sample so a split worker needs its third vote.
            rows = [[MS if bit == (i != slot % 3) else 2 * MS for i in range(3)] for slot, bit in enumerate(bits)]
            for rank in (2, 3):
                for report in (False, True):
                    expected = sum(bits) >= rank
                    result = decide(UNIT, MS, launch_samples(rows), selection="enrolled", worker_rank=rank, report_time=report)
                    self.assertEqual(result.within_limit, expected)
                    self.assertEqual(result.reference_cpu_ns, MS if expected and report else None)
            default = decide(UNIT, MS, launch_samples(rows), selection="enrolled")
            explicit = decide(UNIT, MS, launch_samples(rows), selection="enrolled", worker_rank=3)
            self.assertEqual(default, explicit)

    def test_two_workers_can_pass_and_four_can_fail(self):
        for raw, expected, launches in [(MS, True, 4), (None, False, 8)]:
            result = decide(UNIT, MS, launch_samples([[raw] * 3 for _ in UNIT]), selection="enrolled", worker_rank=2)
            self.assertEqual((result.within_limit, result.launches, result.reference_cpu_ns), (expected, launches, None))
        report = decide(UNIT, MS, launch_samples([[None] * 3 for _ in UNIT]), selection="enrolled",
                        worker_rank=2, report_time=True)
        self.assertEqual((report.within_limit, report.launches, report.reference_cpu_ns), (False, 8, None))

    def test_partial_worker_median_and_last_worker_can_change_exact_time(self):
        rows = [[7, None, 3], [5, 7, 9], [15, 11, None], [None, None], [2, 1, 3]]
        # Exact within-limit medians are 7, 7 and 2. The third worker completes
        # above the reporting threshold but below the rounded native cutoff.
        result = decide(UNIT, 8, launch_samples(rows), selection="enrolled", worker_rank=2, report_time=True)
        self.assertEqual(result.reference_cpu_ns, Fraction(7))
        rows[0] = [8, None, 8]
        self.assertEqual(decide(UNIT, 8, launch_samples(rows), selection="enrolled", worker_rank=2,
                                report_time=True).reference_cpu_ns, Fraction(7))

    def test_invalid_worker_rank_fails_before_launch(self):
        for rank in (None, False, True, 0, 1, 4, 5, 2.0, Fraction(2), "2"):
            with self.subTest(rank=rank), self.assertRaises(ValueError):
                decide(UNIT, MS, lambda _: self.fail("unexpected launch"), selection="enrolled", worker_rank=rank)

    def test_ambiguous_receipt_cannot_vote_or_report_time(self):
        for report in (False, True):
            with self.assertRaises(TimingUnavailable):
                decide(UNIT, MS, lambda r: BoundResult(r, dict(status="Runtime Error")), selection="enrolled",
                       worker_rank=2, report_time=report)

    def test_standardized_observations_on_both_sides_of_each_exact_threshold(self):
        profile = [Calibration(i, Fraction(*pair), Fraction(1)) for i, pair in enumerate(SCALES)]
        for case, samples_us in STANDARDIZED.items():
            raw = [[us * 1000 for us in worker] for worker in samples_us]
            estimate = sorted(w.scale * median(raw[w.slot]) for w in profile)[1]
            for delta in (-1, 0, 1):
                for report in (False, True):
                    with self.subTest(case=case, delta=delta, report=report):
                        decision = decide(profile, estimate + delta, launch_samples(raw), selection="enrolled",
                                          worker_rank=2, report_time=report)
                        self.assertEqual(decision.within_limit, delta >= 0)
                        self.assertEqual(decision.reference_cpu_ns, estimate if report and delta >= 0 else None)


# Standardized native wait4 observations from Aonohako PR 280 at f64dbb899f.
# Each inner triple contains one worker's three launches, in microseconds.
SCALES = (
    (122393290, 111821619),
    (927658805, 857471544),
    (524054173, 522384182),
    (1333195762, 1716575031),
    (173662339, 225267834),
)
STANDARDIZED = {
    "jvm-subset-sum-extended": (
        (497347, 472028, 494445), (635632, 626567, 683081), (756406, 695382, 610877),
        (845194, 830553, 869004), (907053, 858697, 860384),
    ),
    "beam-subset-sum-extended": (
        (519636, 532407, 558421), (538754, 586500, 568998), (602869, 566908, 601183),
        (845587, 850412, 843792), (923030, 815661, 807466),
    ),
    "pypy-subset-sum-extended": (
        (229478, 231526, 230918), (271793, 286262, 287231), (320500, 291936, 323574),
        (372700, 397378, 394588), (405992, 424905, 406594),
    ),
    "js-subset-sum-extended": (
        (342756, 348248, 343846), (382136, 403334, 391644), (403118, 398510, 417853),
        (527924, 573332, 579777), (652078, 603603, 614518),
    ),
    "jvm-euler-trail-extended": (
        (443709, 474723, 459918), (506310, 509891, 562284), (606916, 551823, 544955),
        (677112, 638073, 665802), (697327, 663788, 658161),
    ),
    "beam-euler-trail-extended": (
        (1767725, 1813365, 1808576), (1907493, 2050059, 2050184), (2192770, 2122435, 2140160),
        (2816504, 2594681, 2731119), (2686082, 2559851, 2657861),
    ),
    "pypy-euler-trail-extended": (
        (541486, 544433, 552738), (539546, 604962, 608592), (623718, 577102, 626652),
        (831159, 788038, 773707), (815660, 818692, 773331),
    ),
    "js-euler-trail-extended": (
        (540538, 549938, 589330), (563938, 653750, 608644), (669785, 624384, 626701),
        (839661, 887848, 869358), (884160, 863019, 846658),
    ),
    "jvm-dreaming-long-path": (
        (140256, 142187, 139516), (159360, 166123, 187293), (158156, 168981, 149390),
        (203242, 203131, 179086), (215453, 205530, 207887),
    ),
    "jvm-dreaming-many-trees": (
        (131323, 129244, 124419), (182556, 145940, 160546), (154637, 153527, 162069),
        (166386, 164660, 189989), (211764, 169609, 176458),
    ),
    "beam-dreaming-long-path": (
        (709336, 732110, 719298), (861671, 786418, 823420), (892838, 901320, 931612),
        (1095303, 1121452, 1097655), (1126041, 1091441, 1128028),
    ),
    "beam-dreaming-many-trees": (
        (642985, 610960, 652344), (712355, 714580, 753725), (791613, 793577, 798322),
        (1005664, 952547, 1005726), (1190255, 1042930, 1029896),
    ),
    "pypy-dreaming-long-path": (
        (159388, 166423, 154571), (172726, 200508, 211685), (252515, 229683, 237035),
        (288372, 273650, 328196), (312229, 293961, 316864),
    ),
    "pypy-dreaming-many-trees": (
        (148265, 151273, 162863), (184638, 158642, 159292), (203338, 212944, 211931),
        (259670, 281569, 294511), (326964, 290072, 291643),
    ),
    "js-dreaming-long-path": (
        (328448, 303991, 308799), (340941, 414965, 346090), (376486, 384596, 397247),
        (472200, 458747, 472578), (481425, 487475, 503000),
    ),
    "js-dreaming-many-trees": (
        (275375, 288519, 292567), (317412, 296178, 331253), (389838, 362145, 321037),
        (430732, 486534, 469854), (491111, 468958, 479591),
    ),
}
