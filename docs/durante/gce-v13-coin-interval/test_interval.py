from fractions import Fraction
import unittest

import prepare
import replay


class IntervalTests(unittest.TestCase):
    def test_endpoint_policy(self):
        bounds = Fraction(1, 2), Fraction(5, 4)
        self.assertEqual(replay.decision(8, 10, *bounds), "AC")
        self.assertEqual(replay.decision(20, 10, *bounds), "defer")
        self.assertEqual(replay.decision(21, 10, *bounds), "TLE")

    def test_mixed_decisions_are_visible(self):
        self.assertEqual(replay.unanimous(["defer", "AC", "defer"]), "mixed")
        self.assertEqual(replay.unanimous(["TLE"] * 3), "TLE")

    def test_oracle_against_minimum_coin_dp(self):
        for base in (2, 3, 17):
            coins = [base ** i for i in range(6)]
            dp = [0]
            for target in range(1, 400):
                dp.append(1 + min(dp[target - c] for c in coins if c <= target))
                self.assertEqual(int(prepare.coin_input(target, base)["expected_stdout"]), dp[-1])
