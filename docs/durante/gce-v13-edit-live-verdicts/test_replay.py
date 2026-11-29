from fractions import Fraction
import unittest

from replay import summarize
from verdict import AC, WA, TLE, route


def completion(status, work):
    return dict(status=status,cpu_time_ns=7,work_measurement=dict(complete=True,instructions=work,rep_bytes=0),
                work_measurement_execution=dict(state="complete",output_matches=status==AC,termination_source="stdout"))


class WrongAnswerClock(unittest.TestCase):
    def test_boundary_applies_to_both_completed_verdicts(self):
        for status,decision in ((WA,"wrong_answer"), (AC,"accepted")):
            self.assertEqual(route(completion(status,2_000_000),Fraction(1,2),1),decision)
            self.assertEqual(route(completion(status,2_000_001),Fraction(1,2),1),"fallback")

    def test_wrong_output_requires_a_real_judge_mismatch(self):
        receipt = completion(WA,10)
        for mismatch in (None,True):
            receipt["work_measurement_execution"]["output_matches"]=mismatch
            with self.assertRaises(ValueError):
                route(receipt,1,2)

    def test_wrong_answer_and_timeout_keep_separate_confusion_counts(self):
        rows=[]
        for rep,status in enumerate((WA,TLE,WA)):
            rows.append(dict(cell=[rep,"10","computed-wrong",10],route="fallback",
                             requests=dict(clock=dict(receipt=completion(WA,99)), native=dict(receipt=dict(status=status,cpu_time_ns=5)),
                                           fallback=dict(receipt=dict(status=WA,cpu_time_ns=2)))))
        r=summarize(rows)
        self.assertEqual(r["hybrid_vs_native"],{"WA / WA":2,"WA / TLE":1})
        self.assertFalse(r["meter_vs_native"])
        self.assertEqual(r["cells"]["issued_on_mixed_native"],0)
        self.assertEqual(r["http_requests"],9)
