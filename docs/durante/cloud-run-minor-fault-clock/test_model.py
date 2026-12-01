from fractions import Fraction as F
import unittest

from compare import compare
from model import fit, fleet, medians


class PricesTest(unittest.TestCase):
    def test_relative_fit_and_rank_predict_a_common_target(self):
        controls = [(i + 1, (7 * i) % 13 + 1, (11 * i) % 17 + 1) for i in range(24)]
        truth = [2 * u + 5 * s + 13 * faults for u, s, faults in controls]
        models = [fit(controls, truth, price_faults=enabled) for enabled in (False, True)]
        self.assertGreater(models[0].loss, 0)
        self.assertEqual(models[1].loss, 0)
        self.assertEqual(fleet([(v, 2, 3) for v in [4, 2, 8, 1, 6]], [models[1]] * 5), 53)
        self.assertEqual(models[1].scales[0], F(25, 2))

    def test_rank_tie_uses_earlier_feature(self):
        rows = [(i, 2 * i, 0) for i in range(1, 25)]
        model = fit(rows, [3 * i for i in range(1, 25)], price_faults=True)
        self.assertEqual(model.loss, 0)
        self.assertEqual(model.weights, (F(75, 2), 0, 0))

    def test_boundary_optimum_has_zero_system_price(self):
        rows = [(7, i, 0) for i in range(24)]
        result = fit(rows, [100 - i for i in range(24)], price_faults=False)
        self.assertEqual(result.weights[1], 0)
        self.assertGreater(result.weights[0], 0)

    def test_zero_median_nonzero_column_is_unavailable(self):
        rows = [(1, 2, int(i == 1)) for i in range(24)]
        with self.assertRaisesRegex(ValueError, "zero median"):
            fit(rows, [3] * 24, price_faults=True)
        self.assertEqual(fit(rows, [3] * 24, price_faults=False).loss, 0)

    def test_component_medians_are_computed_separately(self):
        rows = [dict(user_ns=u, system_ns=s, minor_faults=f) for u, s, f in [(3,9,8), (21,1,4), (5,2,7)]]
        self.assertEqual(medians(rows), (5,2,7))


    def test_target_truth_never_changes_either_worker_price(self):
        controls = [f"p{i}" for i in range(24)]
        targets = [f"t{i}" for i in range(8)]
        cases = controls + targets
        controls_truth = {k: [100 + n] * 7 for n, k in enumerate(controls)}
        targets_truth = {k: [130 + n] * 7 for n, k in enumerate(targets)}
        rows = {k: [dict(user_ns=120 + n, system_ns=n % 7 + 1, minor_faults=n % 13 + 1)] * 3
                for n, k in enumerate(cases)}
        original = compare(controls, targets, controls_truth, targets_truth, [rows] * 5)
        targets_truth[targets[0]] = [500] * 7
        altered = compare(controls, targets, controls_truth, targets_truth, [rows] * 5)
        for name, result in original.items():
            self.assertEqual(result["total"], 8)
            self.assertEqual(altered[name]["prices"], result["prices"])
            self.assertEqual(altered[name]["rows"][targets[0]]["estimate_ns"], result["rows"][targets[0]]["estimate_ns"])
            self.assertNotEqual(altered[name]["rows"][targets[0]]["signed_error"], result["rows"][targets[0]]["signed_error"])


if __name__ == "__main__":
    unittest.main()
