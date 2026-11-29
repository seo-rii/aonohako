import random
import unittest

import prepare
from replay import predicted, registered


class CoinClockTests(unittest.TestCase):
    def test_deficit_oracle_matches_independent_amount_dp(self):
        choices = [[1], [1,3,4], [1,4,9,15]]
        rng = random.Random(28)
        for _ in range(50):
            choices.append([1,*rng.sample(range(2,53),5)])
        for coins in choices:
            reference = [0]
            for target in range(1,100):
                reference.append(1+min(reference[target-c] for c in coins if c<=target))
            self.assertEqual([prepare.minimum_coins(i,coins) for i in range(100)],reference)

    def test_exact_work_boundaries(self):
        price = {"lower":"1/2","upper":"2"}
        self.assertEqual(predicted(500000,1,price),"accepted")
        self.assertEqual(predicted(500001,1,price),"fallback")
        self.assertEqual(predicted(2000000,1,price),"fallback")
        self.assertEqual(predicted(2000001,1,price),"timed_out")

    def test_scope_and_limits_are_specific_to_coin(self):
        import coin_panel
        p, _, _ = registered(None)
        cell = [0,"1350041","frontier",5]
        a = {"name":"Main","mode":"exec","data_b64":"AA=="}
        self.assertEqual(coin_panel.request(p,cell,a,"native")["problem_id"],"minimum-coins-live")
        self.assertEqual(coin_panel.request(p,cell,a,"clock")["work_measurement_limits"],p["protocol"]["raw_limits"])


if __name__ == "__main__":
    unittest.main()
