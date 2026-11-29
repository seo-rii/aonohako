from fractions import Fraction as F
from unittest import TestCase

import replay
import cutoff
import prepare


class ClockTests(TestCase):
    def test_lower_rounds_down_after_discount(self):
        values = {("A", "solver1"): [F(1,5)]*5+[F(1,3)], ("B", "solver2"): [F(2,17)]*6}
        minimum, ratio, lower = prepare.discounted(F(2,19), values)
        self.assertEqual((minimum,ratio), (F(2,19),F(3,5)))
        self.assertLessEqual(lower,minimum*ratio)
        self.assertLess(minimum*ratio-lower,F(1,1_000_000))
        with self.assertRaises(ValueError):
            prepare.discounted(F(1),{"partial":[F(1)] * 5})

    def test_plan_and_schedule(self):
        p=prepare.plan()
        self.assertEqual(p["lower"],"10381/200000")
        for phase in ("primary","repeat"):
            cells=[tuple(cell) for cell,_ in cutoff.orders(p,phase)]
            self.assertEqual(len(set(cells)),117)
            self.assertEqual(sum(size=="2750059" and s=="accumulator" and l==17 for _,size,s,l in cells),7)
            for _,labels in cutoff.orders(p,phase):
                self.assertEqual(set(labels),{"baseline","native","adaptive"})
        self.assertEqual(cutoff.price_for(p,"baseline","2750059",17),"upper")
        self.assertEqual(cutoff.price_for(p,"adaptive","2750059",17),"lower")
