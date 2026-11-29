import json
import unittest

from prepare_boundary import PRIOR, candidate, read
from replay_boundary import AC, TLE, WA, CASE, NEIGHBOR, check_target, previous_plan, verify_role


def triplet(verdict, measured_route):
    native = dict(verdict=verdict, route="native", version=None, virtual_ns=None)
    measured = dict(native, route=measured_route, version=1 if measured_route == "confirmed" else None)
    return dict(native=native.copy(), baseline=native.copy(), candidate=measured)


class ModularBoundary(unittest.TestCase):
    def test_identical_answer_with_different_exact_input(self):
        cases = read("cases.json")
        coin_case, neighbor = (cases[k] for k in (CASE, NEIGHBOR))
        self.assertEqual(coin_case["stdin"] + "\n", neighbor["stdin"])
        self.assertNotEqual(coin_case["input_sha256"], neighbor["input_sha256"])
        target, count, *coins = map(int, coin_case["stdin"].split())
        self.assertEqual(count, len(coins))
        # A bit represents one reachable value using exactly this many coins.
        frontier, mask = 1, (1 << (target + 1)) - 1
        depth = 0
        while frontier and frontier.bit_length() <= target:
            next_values = 0
            for coin in coins:
                next_values |= frontier << coin
            frontier = next_values & mask
            depth += 1
        self.assertTrue(frontier >> target)
        remainder, greedy = target, 0
        for coin in sorted(coins, reverse=True):
            used, remainder = divmod(remainder, coin)
            greedy += used
        for row in cases.values():
            self.assertEqual(row["expected_stdout"], f"{depth}\n")
            self.assertEqual(row["incorrect_stdout"], f"{-1 if remainder else greedy}\n")
            self.assertNotEqual(row["expected_stdout"], row["incorrect_stdout"])

    def test_role_contains_exactly_two_new_deadlines(self):
        reg = json.loads((PRIOR / "registration.json").read_bytes())
        _, _, roles = previous_plan(reg)
        stdin_hash = read("cases.json")[CASE]["input_sha256"]
        for role, prior in roles.items():
            public = role == "controller"
            after = candidate(prior, public)
            verify_role(prior, after, stdin_hash, public)
            value = json.loads(after)
            key = "AONOHAKO_DURANTE_JUDGE_CASES"
            registry = json.loads(value[key])
            registry["cases"][-1]["time_ms"] = 49
            value[key] = json.dumps(registry)
            with self.assertRaises(ValueError):
                verify_role(prior, json.dumps(value), stdin_hash, public)

    def test_bundle_deadlines_require_agreement_and_confirmed_timeout(self):
        tight = [triplet(TLE, "confirmed") for _ in range(3)]
        for row in tight:
            row["candidate"]["crossed_prefix_ns"] = 27_000_001
        record, failures = check_target("bundles", 27, tight)
        self.assertFalse(failures)
        self.assertEqual(record["crossed_prefix_ns"], [27_000_001] * 3)
        tight[0]["baseline"]["verdict"] = AC
        self.assertTrue(check_target("bundles", 27, tight)[1])
        self.assertTrue(check_target("bundles", 27, [triplet(TLE, "direct")])[1])
        self.assertFalse(check_target("bundles", 48, [triplet(AC, "confirmed")])[1])
        self.assertTrue(check_target("bundles", 48, [triplet(TLE, "confirmed")])[1])

    def test_greedy_judges_its_actual_wrong_output(self):
        self.assertFalse(check_target("greedy", 27, [triplet(WA, "direct")])[1])
        self.assertTrue(check_target("greedy", 48, [triplet(AC, "direct")])[1])


if __name__ == "__main__":
    unittest.main()
