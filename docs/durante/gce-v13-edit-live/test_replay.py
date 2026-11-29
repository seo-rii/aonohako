import unittest

from panel import AC, TLE, route
from replay import summarize, trace_pid


def finished(work):
    return {"status": AC, "work_measurement": {"complete": True, "instructions": work, "rep_bytes": 0},
            "work_measurement_execution": {"termination_source": "stdout", "output_matches": True}}


class LiveFallbackTests(unittest.TestCase):
    def test_upper_price_is_inclusive_at_deadline(self):
        self.assertEqual(route(finished(2_000_000), "1/2", 1), "accepted")
        self.assertEqual(route(finished(2_000_001), "1/2", 1), "fallback")
        incomplete = finished(2)
        incomplete["work_measurement"]["complete"] = False
        with self.assertRaises(ValueError):
            route(incomplete, "1/2", 1)

    def test_timeout_requires_a_work_clock_stop(self):
        for cause in ("durante_work_clock", "durante_work_clock_final"):
            receipt = {"status": TLE, "work_measurement_execution": {"termination_source": cause}}
            self.assertEqual(route(receipt, "1/2", 1), "timed_out")
        receipt["work_measurement_execution"]["termination_source"] = "wall_time"
        with self.assertRaises(ValueError):
            route(receipt, "1/2", 1)

    def test_native_control_does_not_supply_the_fallback_result_or_cost(self):
        trials = []
        for i in range(3):
            control = {"receipt": {"status": TLE, "cpu_time_ns": 5}}
            clock = finished(2_000_001)
            clock["cpu_time_ns"] = 12
            trials.append({"cell": [i,"10","solver",1], "route": "fallback",
                           "requests": {"native": control, "clock": {"receipt": clock},
                                        "fallback": {"receipt": {"status": AC, "cpu_time_ns": 3}}}})
        result = summarize(trials)
        self.assertEqual(result["hybrid_outcomes"], {"false_ac": 3})
        self.assertEqual(result["meter_outcomes"], {})
        self.assertEqual(result["http_requests"], 9)
        self.assertEqual(result["total_hybrid_over_native_cpu"], "3")
        self.assertFalse(result["meter_criterion"])

    def test_a_native_execution_requires_single_cpu_and_shared_pid(self):
        template = "task [001] .... sched_process_exec: filename={} pid={} old_pid=1"
        lines = [template.format("/opt/durante/server", 54), template.format("/box/Main", 54)]
        self.assertEqual(trace_pid(lines, False), 54)
        with self.assertRaises(ValueError):
            trace_pid([lines[0], lines[1].replace("[001]", "[000]")], False)
        with self.assertRaises(ValueError):
            trace_pid([lines[0], template.format("/box/Main", 63)], False)


if __name__ == "__main__":
    unittest.main()
