"""The original role, mathematical coin answers and qualification conditions are reproducible."""
import json
import unittest

from prepare_coins120 import candidate, read
from replay_coins120 import AC, TLE, candidate_cell, complete_clock_accuracy, plan_and_roles


def sample(verdict, route):
    return dict(verdict=verdict, route=route, version=1 if route == "confirmed" else None, virtual_ns=None)


class CoinBoundaries(unittest.TestCase):
    def test_oracle_and_greedy(self):
        for row in read("cases.json").values():
            target, n, *coins = map(int, row["stdin"].split())
            self.assertEqual(n, len(coins))
            largest = max(coins)
            best = (target + largest - 1) // largest
            deficit = best * largest - target
            q, r = divmod(deficit, 31)
            self.assertIn(largest - 31, coins)
            self.assertIn(largest - 1, coins)
            self.assertEqual(q * (largest - 31) + r * (largest - 1) + (best - q - r) * largest, target)
            self.assertGreaterEqual(best - q - r, 0)
            self.assertEqual(f"{best}\n", row["expected_stdout"])
            change, count = target, 0
            for c in sorted(coins, reverse=True):
                used, change = divmod(change, c)
                count += used
            self.assertEqual(change, 0)
            self.assertEqual(f"{count}\n", row["incorrect_stdout"])
            self.assertNotEqual(count, best)

    def test_only_new_role_scopes_change(self):
        from replay_size import plan_and_roles as previous
        from prepare_coins120 import PRIOR
        _, _, originals = previous(json.loads((PRIOR / "registration.json").read_bytes()))
        plan, _, roles = plan_and_roles(read("registration.json"))
        self.assertEqual(plan["protocol"]["arms"], ["native", "baseline", "candidate"])
        self.assertEqual(len(plan["protocol"]["cells"]), 48)
        for role, data in originals.items():
            name = "AONOHAKO_DURANTE_JUDGE_CASES"
            before, after = json.loads(data), json.loads(roles[role])
            self.assertEqual(roles[role], candidate(data, read("cases.json"), role == "controller"))
            self.assertEqual(dict(before, **{name: after[name]}), after)
            prior, new = json.loads(before[name]), json.loads(after[name])
            self.assertEqual(new["schema"], prior["schema"])
            self.assertEqual(new["cases"][:17], prior["cases"])
            cells = read("cases.json")
            self.assertEqual(len(new["cases"]), 20)
            self.assertEqual({r["stdin_sha256"] for r in new["cases"][17:]}, {c["input_sha256"] for c in cells.values()})
            for r in new["cases"][17:]:
                self.assertEqual(r["time_ms"], 120)
                self.assertEqual(r.get("confirm_completed_cpu"), True if role == "controller" else None)

    def test_accuracy_counts_completed_cells_once_and_excludes_censored_repetitions(self):
        cells = {key: dict(complete_virtual_ns=samples, complete_virtual_to_native=ratio)
                 for key, samples, ratio in [("fast", [1, 1, 1], 1.0), ("slow", [2, 2, 2], 1.5),
                                             ("partial", [10], 5.0), ("crossing", [], None)]}
        self.assertEqual(complete_clock_accuracy(cells, 3),
                         dict(counted_cells=2, censored_cells=2, within_20_percent=1, median_abs_relative_error=0.25))
        self.assertIsNone(complete_clock_accuracy({"crossing": cells["crossing"]}, 3)["median_abs_relative_error"])

    def test_large_bundles_rejects_mixed_native_even_when_confirmed(self):
        row = dict(native=sample(AC, "native"), baseline=sample(TLE, "native"), candidate=sample(AC, "confirmed"))
        self.assertEqual(candidate_cell([row] * 3, False)[1], [])
        self.assertTrue(candidate_cell([row] * 3, True)[1])
        row["baseline"] = sample(AC, "native")
        self.assertEqual(candidate_cell([row] * 3, True)[1], [])
