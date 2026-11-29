import unittest
from unittest.mock import patch
import reprice


class Repricing(unittest.TestCase):
    def test_fit_uses_only_complete_boot_medians(self):
        def cell(solver, values, reference):
            return dict(input="graph", solver=solver, ample_native_cpu_ns=reference,
                        limits={"64": dict(terminal_estimates_ns=values)})
        timing = {b: dict(cells=[cell("a", [190, 200, 900], [99, 100, 101]),
                                  cell("b", [400]*3, [100]*3), cell("partial", [1], [100]*3)])
                  for b in reprice.BOOTS}
        policy = dict(method="weighted-work-nanoseconds-v1", instruction_ns_numerator=100,
                      rep_byte_ns_numerator=100, ns_denominator=800)
        fit = reprice.fit(timing, policy)
        self.assertEqual(fit["minimax_scale"], [1, 3])
        self.assertEqual(fit["revised_numerator"], 33)
        self.assertEqual(len(fit["observations"]), 4)
        self.assertEqual(reprice.ceil_ns(2, 33, 800), 1)

    def test_counters_for_completion_only(self):
        parts = dict(instructions=100, movs_bytes=2, stos_bytes=3)
        direct = dict(work_measurement_judgment=dict(state="complete"),
                      work_measurement=dict(instructions=100, rep_breakdown=parts))
        self.assertEqual(reprice.work_units(direct), 105)
        v2 = dict(work_measurement_confirmation=dict(version=2, clock=dict(progress=parts)))
        self.assertEqual(reprice.work_units(v2), 105)
        self.assertIsNone(reprice.work_units(dict(work_measurement_confirmation=dict(version=1))))
        self.assertIsNone(reprice.work_units({}))

    def test_nominal_boundary_and_unanimity(self):
        ns = reprice.NOMINAL
        self.assertEqual(reprice.deadline_comparison([ns]*3, {"Accepted"}), "agrees")
        self.assertEqual(reprice.deadline_comparison([ns]*3, {"Time Limit Exceeded"}), "false_pass")
        self.assertEqual(reprice.deadline_comparison([ns+1]*3, {"Accepted"}), "false_timeout")
        self.assertEqual(reprice.deadline_comparison([ns, ns+1, ns], {"Accepted"}), "mixed_virtual")
        self.assertEqual(reprice.deadline_comparison([ns]*3, {"Accepted","Time Limit Exceeded"}), "mixed_native")

    def test_held_out_union_and_incomplete_control(self):
        plan = dict(dc_keys=["old","tree"], dc_solvers=["fast","new"], holdout_key="tree", new_solvers=["new"])
        pairs = {}
        for b in reprice.BOOTS:
            for key in plan["dc_keys"]:
                for s in plan["dc_solvers"]:
                    for i in range(3):
                        pairs[b,i,key,s,4000,"full-clock"] = dict(native=dict(verdict="Accepted",final_cpu_ns=10),
                            candidate=dict(work_units=10,estimated_time_ns=20))
                        pairs[b,i,key,s,64,"correct"] = dict(native=dict(verdict="Accepted"))
        price = dict(original_numerator=2, revised_numerator=1, denominator=1)
        with patch.object(reprice,"verify_calibration",return_value=price):
            first = reprice.evaluate(plan,pairs)
            self.assertTrue(first["passes_accuracy_test"])
            revised = first["boots"]["primary"]["groups"]["held_out"]["revised"]
            self.assertEqual((revised["total_pairs"],revised["within_20_percent"]), (3,3))
            pairs["repeat",1,"tree","new",4000,"full-clock"]["candidate"]["work_units"] = None
            second = reprice.evaluate(plan,pairs)
            self.assertFalse(second["passes_accuracy_test"])
            revised = second["boots"]["repeat"]["groups"]["held_out"]["revised"]
            self.assertEqual((revised["total_pairs"],revised["complete_pairs"]), (3,2))


if __name__ == "__main__":
    unittest.main()
