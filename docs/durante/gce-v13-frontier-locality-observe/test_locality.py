import unittest

from prepare_locality import plan, protocol
from replay_locality import frozen_estimates, paired_contrasts, verify_predictions


class PublicLocality(unittest.TestCase):
    def test_permutations_ties_and_unavailable_predictions(self):
        rows = []
        for width in ("narrow","wide"):
            for scale in (2,11,41):
                for direction in ("forward","reverse"):
                    fw = direction == "forward"
                    r = dict(family=f"{width}-{direction}",scale=scale, queue_visits=10,fill_visits=2,
                             visited_reads=9,allocated_bytes=100,shadow_misses=3,
                             independent_native_ns=[8,9,10] if fw else [11,12,13],
                             independent_median_ns=9 if fw else 12,
                             forecast_ns={"tie":12,"agrees":8 if fw else 12,"missing":None})
                    rows.append(r)
        pairs = paired_contrasts(rows, ("tie","agrees","missing"))
        self.assertEqual(len(pairs),6)
        for p in pairs:
            self.assertEqual(p["direction_agrees"], dict(tie=False,agrees=True,missing=None))
            self.assertTrue(p["native_ranges_separate"])
            self.assertEqual(p["reverse_minus_forward_native_ns"],3)
        rows[1]["visited_reads"] += 1
        with self.assertRaisesRegex(ValueError,"different search sizes"):
            paired_contrasts(rows, ("tie",))

    def test_frozen_fit_uses_inclusive_fill_brackets(self):
        spec = dict(startup_knots=[(2,100),(4,120)], rates={"m":dict(queue=2, rejections=3, misses=4)})
        f = dict(queue_visits=10, visited_reads=8, shadow_misses=2, fill_visits=2)
        for count, forecast in ((1,None),(2,134),(3,144),(4,154),(5,None)):
            self.assertEqual(frozen_estimates(spec, dict(f,fill_visits=count))["m"], forecast)

    def test_blind_counts_and_payload(self):
        spec=protocol()
        verify_predictions(spec)
        p,_=plan()
        self.assertEqual(len({r["input_sha256"] for r in p["cases"].values()}),18)
        for name, case in p["cases"].items():
            features=spec["features"][name]
            self.assertLessEqual(features["shadow_misses"],features["visited_reads"])
            self.assertLessEqual(features["visited_reads"],features["queue_visits"])
            self.assertEqual(case["expected_stdout"],{"narrow-reachable":"215\n","wide-reachable":"22\n"}.get(case["family"],"-1\n"))
