import unittest

from prepare_cost import HERE, SHARED, load
from replay_shared import AC, PHASES, TLE, WA
from score_cost import costs, gates, score


class MatchedClockCost(unittest.TestCase):
    def setUp(self):
        self.plan = load(SHARED / "plan.json")
        self.thresholds = load(HERE / "protocol.json")["thresholds"]
        self.plan["protocol"].update(arms=["native", "baseline", "candidate"], thresholds=self.thresholds)
        self.triples = {}
        for phase in PHASES:
            for rep in range(3):
                for size, solver, limit, mode in self.plan["protocol"]["cells"]:
                    status = WA if mode == "wrong" else AC
                    measured = "native" if mode == "swapped-id" else "direct"
                    native = dict(route="native", verdict=status, final_cpu_ns=25, elapsed_ns=40, first_cpu_ns=None)
                    self.triples[phase, rep, size, solver, limit, mode] = dict(
                        native=native, baseline=dict(native, route=measured, final_cpu_ns=100, elapsed_ns=100),
                        candidate=dict(native, route=measured, final_cpu_ns=90, elapsed_ns=105))

    def test_inclusive_cost_thresholds_and_independent_controls(self):
        result = score(self.plan, self.triples)
        self.assertTrue(result["passes"])
        self.assertEqual(result["boots"]["primary"]["eligible"]["trials"], 105)
        self.assertEqual(result["boots"]["primary"]["swapped_controls"]["trials"], 6)
        self.assertEqual(result["boots"]["primary"]["with_controls"]["trials"], 111)
        key = next(k for k in self.triples if k[0] == "primary" and k[-1] == "correct")
        self.triples[key]["candidate"]["elapsed_ns"] += 1
        self.assertFalse(score(self.plan, self.triples)["boots"]["primary"]["checks"]["caller_elapsed"])

    def test_confirmation_cpu_and_matched_positions(self):
        samples = list(self.triples.values())[:2]
        samples[0]["baseline"].update(route="confirmed", first_cpu_ns=5)
        samples[1]["candidate"].update(route="confirmed", first_cpu_ns=3)
        result = costs(samples)
        self.assertEqual(result["arms"]["candidate"]["total_cpu_ns"], 183)
        self.assertEqual(result["baseline_direct"], 1)
        self.assertEqual(result["retained_baseline_direct"], 0)
        self.assertFalse(gates(result, self.thresholds, True)["matched_retention"])

    def test_route_groups_partition_eligible_cost_and_keep_first_attempt_cpu(self):
        key = next(k for k in self.triples if k[0] == "primary" and k[-1] == "correct")
        self.triples[key]["candidate"].update(route="confirmed", first_cpu_ns=9)
        boot = score(self.plan, self.triples)["boots"]["primary"]
        groups = {(r["baseline_route"], r["candidate_route"]): r["cost"] for r in boot["route_pairs"]}
        self.assertEqual(set(groups), {("direct", "direct"), ("direct", "confirmed")})
        self.assertEqual(groups["direct", "confirmed"]["arms"]["candidate"]["first_cpu_ns"], 9)
        self.assertEqual(groups["direct", "confirmed"]["trials"], 1)
        self.assertEqual(sum(r["trials"] for r in groups.values()), boot["eligible"]["trials"])
        for arm in ("native", "baseline", "candidate"):
            for metric in ("first_cpu_ns", "final_cpu_ns", "total_cpu_ns", "elapsed_ns"):
                self.assertEqual(sum(r["arms"][arm][metric] for r in groups.values()),
                                 boot["eligible"]["arms"][arm][metric])

    def test_matched_coverage_is_inclusive_at_the_registered_percentages(self):
        sample = costs(list(self.triples.values())[:10])
        sample.update(baseline_direct=10, retained_baseline_direct=9)
        self.assertTrue(gates(sample, self.thresholds, True)["matched_retention"])
        sample["retained_baseline_direct"] = 8
        self.assertFalse(gates(sample, self.thresholds, True)["matched_retention"])
        self.assertTrue(gates(sample, self.thresholds, False)["matched_retention"])
        sample["retained_baseline_direct"] = 7
        self.assertFalse(gates(sample, self.thresholds, False)["matched_retention"])

    def test_no_swapped_id_cost_can_change_the_gate(self):
        for key, triple in self.triples.items():
            if key[-1] == "swapped-id":
                triple["candidate"]["final_cpu_ns"] = 10**9
        result = score(self.plan, self.triples)
        self.assertTrue(result["passes"])
        self.assertGreater(result["boots"]["repeat"]["with_controls"]["arms"]["candidate"]["total_cpu_ns"], 10**9)

    def test_one_family_can_exceed_cost_with_combined_savings(self):
        for key, triple in self.triples.items():
            graph = self.plan["problem_ids"][key[2]] == "shortest-paths-pilot"
            triple["candidate"]["final_cpu_ns"] = 104 if graph else 30
        result = score(self.plan, self.triples)
        self.assertFalse(result["passes"])
        boot = result["boots"]["primary"]
        self.assertTrue(boot["checks"]["cpu"])
        self.assertFalse(boot["problems"]["shortest-paths-pilot"]["checks"]["cpu"])

    def test_both_arms_require_accurate_public_verdicts(self):
        key = next(k for k in self.triples if k[-1] == "correct")
        self.triples[key]["baseline"]["verdict"] = TLE
        result = score(self.plan, self.triples)
        self.assertFalse(result["passes"])
        self.assertFalse(result["accuracy"]["baseline"]["passes"])
        self.assertTrue(result["accuracy"]["candidate"]["passes"])

    def test_missing_or_unaccounted_attempt_rejected(self):
        key = next(iter(self.triples))
        self.triples[key]["candidate"].update(route="confirmed", first_cpu_ns=None)
        with self.assertRaisesRegex(ValueError, "first-attempt"):
            score(self.plan, self.triples)
        del self.triples[key]["candidate"]
        with self.assertRaisesRegex(ValueError, "incomplete"):
            score(self.plan, self.triples)


if __name__ == "__main__":
    unittest.main()
