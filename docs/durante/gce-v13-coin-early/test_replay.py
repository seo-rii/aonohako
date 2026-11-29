from collections import Counter
import unittest

from replay import cutoff, registered
from prepare import choose


class RoutingTests(unittest.TestCase):
    def test_factors_need_fallback_without_any_direct_timeout(self):
        self.assertEqual(choose({"1/2":Counter(timed_out=3),"4/3":Counter(fallback=2,accepted=1),
                                 "2":Counter(fallback=1,timed_out=1),"4":Counter(accepted=3)}),["4/3"])

    def test_upper_crossings_always_return_to_native(self):
        for origin in ("durante_work_clock","durante_work_clock_final"):
            rc={"status":"Time Limit Exceeded","work_measurement_execution":{"termination_source":origin}}
            self.assertEqual(cutoff.decision(rc,"upper","1/2",17),"fallback")
            self.assertEqual(cutoff.decision(rc,"lower","1/2",17),"timed_out")

    def test_frozen_selection_and_regression_are_separate(self):
        p,_,_=registered(None)
        self.assertEqual(set(p["early_factors"]),{"4/3","2"})
        self.assertEqual(cutoff.price_for(p,"baseline","2750059",17),"lower")
        self.assertEqual(cutoff.price_for(p,"adaptive","2750059",17),"upper")
        self.assertEqual(cutoff.price_for(p,"adaptive","1730039",6),"lower")
        self.assertEqual(cutoff.price_for(p,"adaptive","1730039",16),"upper")
        self.assertEqual(len(list(cutoff.orders(p,"primary"))),103)


if __name__=="__main__":
    unittest.main()
