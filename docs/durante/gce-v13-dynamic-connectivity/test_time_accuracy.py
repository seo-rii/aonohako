import unittest

from time_accuracy import estimate_ns, timing_accuracy


class TimeAccuracy(unittest.TestCase):
    def test_same_integer_rounding_for_direct_and_completed_wa(self):
        policy = dict(method="weighted-work-nanoseconds-v1", instruction_ns_numerator=2,
                      rep_byte_ns_numerator=3, ns_denominator=4)
        plan = dict(models={"candidate": dict(binding="frozen", policy=policy)})
        counts = dict(instructions=9, movs_bytes=2, stos_bytes=1)
        measurement = dict(instructions=9, rep_breakdown=counts)
        direct = dict(work_measurement_judgment=dict(state="complete", verdict="Accepted", estimated_time_ns=7),
                      work_measurement_execution=dict(time_estimate=dict(nanoseconds=7)), work_measurement=measurement)
        completion = dict(work_measurement_confirmation=dict(version=2, measured_verdict="Wrong Answer",
                             clock=dict(model_binding="frozen", progress=counts)))
        self.assertEqual(estimate_ns(plan, "candidate", direct), 7)
        self.assertEqual(estimate_ns(plan, "candidate", completion), 7)
        wrong = dict(direct, work_measurement_judgment=dict(state="complete", verdict="Wrong Answer"))
        self.assertEqual(estimate_ns(plan, "candidate", wrong), 7)
        wrong["work_measurement_execution"] = dict(time_estimate=dict(nanoseconds=8))
        with self.assertRaises(ValueError):
            estimate_ns(plan, "candidate", wrong)
        self.assertIsNone(estimate_ns(plan, "candidate", dict(work_measurement_confirmation=dict(version=1))))
        self.assertIsNone(estimate_ns(plan, "candidate", {}))
        self.assertIsNone(estimate_ns(plan, "native", direct))
        direct["work_measurement_judgment"]["estimated_time_ns"] = 6
        with self.assertRaises(ValueError):
            estimate_ns(plan, "candidate", direct)

    def test_complete_partial_and_censored_medians_are_distinct(self):
        plan = dict(dc_keys=["test"], dc_solvers=["point", "censored", "partial", "missing"],
                    inputs={"test": dict(limits_ms=[32, 64])})
        pairs = {}
        for phase in ("primary", "repeat"):
            for solver in plan["dc_solvers"]:
                for i in range(3):
                    verdict = "Time Limit Exceeded" if solver == "missing" and i == 0 else "Accepted"
                    pairs[phase, i, "test", solver, 1000, "off-limit"] = dict(
                        native=dict(verdict=verdict, final_cpu_ns=50_000_000))
                    for ms in (32, 64):
                        crossed = ms == 32 or solver == "censored" or (solver == "partial" and i == 2)
                        row = dict(estimated_time_ns=None if crossed else 60_000_000,
                                   confirmation="virtual_clock" if crossed else None)
                        pairs[phase, i, "test", solver, ms, "correct"] = dict(candidate=row)
        boot = timing_accuracy(plan, pairs)["primary"]
        self.assertEqual(boot["largest_limit_counts"], dict(within_20_percent=1, outside_20_percent=0,
                             known_over_20_percent_from_crossings=1, unresolved=2))
        point, slow, partial, missing = (c["limits"]["64"] for c in boot["cells"])
        self.assertEqual(point["signed_error_percent"], 20)
        self.assertEqual(slow["strict_lower_bound_ns"], 64_000_000)
        self.assertNotIn("median_estimate_ns", slow)
        self.assertNotIn("signed_error_percent", partial)
        self.assertNotIn("signed_error_percent", missing)


if __name__ == "__main__":
    unittest.main()
