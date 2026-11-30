import unittest

from prepare import plan, protocol
from replay import forecasts, support_summary
from observe_panel import schedule


class ShortFrontier(unittest.TestCase):
    def test_registered_holdouts_and_unchanged_search(self):
        p, _ = plan()
        spec = protocol()
        self.assertEqual(len({c["input_sha256"] for c in p["cases"].values()}),12)
        for family, visits in spec["visits_by_family"].items():
            base = p["cases"][f"frontier-{family}-x1"]
            for scale in (1,8,32):
                name = f"frontier-{family}-x{scale}"
                c = p["cases"][name]
                target, count, *coins = map(int, c["stdin"].split())
                raw = list(map(int, base["stdin"].split()))
                self.assertEqual([target, *coins], [scale * x for x in [raw[0], *raw[2:]]])
                self.assertEqual((count, len(coins), c["expected_stdout"]), (6,6,base["expected_stdout"]))
                price = forecasts(spec, name, visits)
                old = forecasts(spec, f"frontier-{family}-x1", visits)
                self.assertEqual(price["historical_hot"], old["historical_hot"])
                self.assertAlmostEqual(price["shared_offset_hot_allocation"] - old["shared_offset_hot_allocation"],
                                       (target-base["target"])*spec["prices"]["shared_offset_hot_allocation"]["ns_per_allocated_byte"])
        for phase in ("primary","repeat"):
            runs = [(rep,*cell,arm) for rep, cell,arm in schedule(p,phase)]
            self.assertEqual(len(runs), 72)
            self.assertEqual(len(set(runs)),72)

    def test_partial_outside_receipt_cannot_qualify_cell(self):
        def cell(inside, complete=True):
            obs = [dict(shared_interpolation=v, forecast_ns={}) if v is not None else dict(unavailable="no report") for v in inside]
            return dict(complete=complete, signed_relative_error={"shared":0.25}, observation_samples=obs)
        s = support_summary([cell([True,True,True]),cell([False,True,True]),cell([True,None,True],False)])
        self.assertEqual((s["inside_receipts"],s["complete_receipts"],s["inside_cells"]),(7,8,1))
        self.assertEqual(s["accuracy"]["within_20_percent"],0)
