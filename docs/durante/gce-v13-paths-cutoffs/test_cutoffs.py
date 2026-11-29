import unittest

from verify_cutoffs import AC, TLE, probe, registered


class CutoffProbes(unittest.TestCase):
    def test_one_mixed_native_error_is_preserved(self):
        center = dict(size="n",solver="s",hypothesis="false_tle")
        rows = []
        for rep,status in enumerate((TLE,AC,TLE)):
            rows.append(dict(cell=[rep,"n","s",25],route="timed_out",requests={
                "native":{"receipt":{"status":status,"cpu_time_ns":1}},
                "clock":{"receipt":{"status":TLE,"work_measurement_execution":{"termination_source":"durante_work_clock"}}}}))
        outcome = probe(rows,center,25)
        self.assertTrue(outcome["mixed_native"])
        self.assertEqual(outcome["direct_errors"],{"false_tle":1})
        self.assertFalse(outcome["all_three_match_hypothesis"])

    def test_fresh_native_fallback_is_not_a_direct_error(self):
        center = dict(size="n",solver="s",hypothesis="false_ac")
        base = dict(route="fallback",requests={"native":{"receipt":{"status":TLE,"cpu_time_ns":42}},
            "clock":{"receipt":{"status":AC,"work_measurement_execution":{"termination_source":"stdout"}}},
            "fallback":{"receipt":{"status":AC}}})
        result = probe([dict(base,cell=[i,"n","s",39]) for i in range(3)],center,39)
        self.assertEqual(result["direct_errors"],{})
        self.assertEqual([r["fallback"] for r in result["probes"]],[AC]*3)

    def test_registered_neighbors(self):
        plan,reg,_ = registered()
        self.assertEqual(reg["expected_rows"],{".":48})
        self.assertEqual(plan["inputs"]["18017"]["limits_ms"],[24,25,26,3000])
        self.assertEqual(plan["inputs"]["28517"]["limits_ms"],[38,39,40,3000])


if __name__ == "__main__":
    unittest.main()
