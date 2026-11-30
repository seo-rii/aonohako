import unittest

from prepare_fill import protocol
from replay_fill import FILL, forecast, join
from replay_observe import summarize


class FillTransfer(unittest.TestCase):
    def test_registered_receipts_match_both_sites_and_five_knot_curve(self):
        spec = protocol()
        visits, prices, receipts = join(spec)
        self.assertEqual(len(receipts),12)
        for family in {c["family"] for c in spec["cases"].values()}:
            by_scale = {c["scale"]:visits[n] for n,c in spec["cases"].items() if c["family"] == family}
            self.assertEqual(set(by_scale), {3,15,39})
            self.assertEqual(len({h for h,_ in by_scale.values()}), 1)
            self.assertEqual([by_scale[s][1] for s in sorted(by_scale)], [9232,46095,119821])
        for name, receipt in receipts.items():
            self.assertEqual(prices[name][FILL], receipt["forecast_ns"])

    def test_fill_curve_includes_ends_and_declines_extrapolation(self):
        model = protocol()["model"]
        for c in model["knots"]:
            prediction = forecast(model, c["queue_visits"], c["fill_visits"], c["allocation_bytes"])
            self.assertAlmostEqual(prediction[FILL], c["median_native_ns"])
        for v in (model["knots"][0]["fill_visits"]-1, model["knots"][-1]["fill_visits"]+1):
            prediction = forecast(model, 6, v, 32)
            self.assertIsNone(prediction[FILL])
            self.assertGreater(prediction["historical_hot"], 0)

    def test_missing_model_price_preserves_other_prices_and_complete_observations(self):
        p = dict(protocol={"cells":[["c","frontier"]]}, repetitions=3, arms=["native","observe"], solvers=["frontier"])
        paired = {}
        for i in range(3):
            for arm in p["arms"]:
                sample = dict(native_primary_ns=100, elapsed_ns=150)
                if arm == "observe":
                    sample["forecast_ns"] = {"shared":100, FILL:None if i == 1 else 100}
                paired["c","frontier",i,arm] = sample
        boot = summarize(p, paired, ("shared",FILL))
        self.assertEqual(boot["complete_cells"], 1)
        self.assertEqual(boot["overall"]["shared"]["within_20_percent"], 1)
        self.assertEqual(boot["overall"][FILL]["within_20_percent"], 0)
        self.assertIsNone(boot["cells"][0]["signed_relative_error"][FILL])
        self.assertIsNone(boot["overall"][FILL]["max_abs_relative_error"])
