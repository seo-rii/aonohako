"""Exercise the exact replay and corruption checks for each part of the proof."""
from copy import deepcopy
import json
import unittest

from bounds import HERE, panel, verify


class BoundsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = panel()
        cls.certificates = json.loads((HERE / "certificates.json").read_bytes())

    def test_exact_bounds_exceed_thirty_percent(self):
        for model, matrix in self.panel.items():
            with self.subTest(model=model):
                self.assertEqual(len(matrix), 32)
                optimum, pair = verify(matrix, self.certificates[model])
                self.assertGreaterEqual(optimum, pair)
                self.assertGreater(10 * pair, 3)

    def test_primal_and_dual_and_pair_must_each_validate(self):
        model = "components"
        for change, reason in (("weights", "primal"), ("dual", "dual"), ("pair", "pair")):
            cert = deepcopy(self.certificates[model])
            if change == "weights":
                cert["weights"][0] = "1"
            elif change == "dual":
                cert["dual"][0]["sign"] *= -1
            else:
                cert["pair"]["minimum_ratio"] = "2"
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, reason):
                verify(self.panel[model], cert)


if __name__ == "__main__":
    unittest.main()
