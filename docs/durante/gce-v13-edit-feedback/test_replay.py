import unittest
from fractions import Fraction as F

import replay


class Scores(unittest.TestCase):
    def test_independent_prices_and_controls(self):
        r = dict(work=100,memory_kib=8)
        feat = dict(feedback=0,word=7)
        self.assertEqual([replay.score(r,feat,m,F(3,2),F(1,4)) for m in replay.MODELS[1:]],
                         [100,100,F(221,2),102,102])
        feat["feedback"] = 5
        self.assertEqual(replay.score(r,feat,"combined",F(3,2),F(1,4)), F(219,2))

    def test_missing_input_does_not_issue(self):
        r = dict(work=10,memory_kib=None)
        self.assertIsNone(replay.score(r,None,"combined",1,1))
        self.assertIsNone(replay.score(r,None,"feedback",1,1))
        self.assertEqual(replay.score(r,None,"work",1,1),10)
        self.assertIsNone(replay.summary_median([12,None,14]))
        self.assertEqual(replay.status(None,10),"unavailable")

    def test_deadline_equality_and_score_medians(self):
        self.assertEqual(replay.status(F(21,2),F(21,2)),"AC")
        self.assertEqual(replay.status(F(21,2),10),"TLE")
        self.assertEqual(replay.summary_median([F(2),F(8),F(4)]),4)
