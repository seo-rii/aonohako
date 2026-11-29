import unittest
from unittest.mock import patch

import replay


def row():
    # Absolute timestamps deliberately include idle time between arms.
    fixture = dict(timings={"native": dict(start=10, encoded=12, end=30),
                         "adaptive": dict(start=40, encoded=43, end=84),
                         "baseline": dict(start=90, encoded=92, end=110)},
                routes={"adaptive": "fallback", "baseline": "accepted"},
                requests={"native": dict(begin=13, returned=29),
                          "adaptive": dict(begin=45, returned=60),
                          "adaptive_fallback": dict(begin=63, returned=82),
                          "baseline": dict(begin=94, returned=109)})
    for call in fixture["requests"].values():
        call.update(receipt={"wall_time_ms": 1}, stdout="1\n")
    return fixture


class TimelineTests(unittest.TestCase):
    def validate(self, trial):
        order = ["native", "adaptive", "baseline"]
        with patch.object(replay.cutoff, "orders", return_value=[([], order)]):
            replay.validate_timelines([trial], {}, "primary")

    def test_whole_arm_includes_immediate_retry_and_decision(self):
        trial = row()
        self.validate(trial)
        stats = replay.costs([trial], "adaptive")
        self.assertEqual((stats["sum_reported_target_wall_ms"], stats["streamed_stdout_bytes"]), (2, 4))
        self.assertEqual((stats["total_ns"], stats["base64_ns"], stats["initial_http_ns"],
                          stats["fallback_http_ns"], stats["request_setup_and_routing_ns"]), (44, 3, 15, 19, 7))

    def test_rejects_retry_outside_clock_and_overlapping_controls(self):
        for label, field, ns in [("adaptive_fallback", "begin", 59), ("adaptive_fallback", "returned", 85),
                                 ("native", "returned", 50)]:
            trial = row()
            trial["requests"][label][field] = ns
            with self.subTest(label=label, field=field), self.assertRaisesRegex(ValueError, "nonmonotonic"):
                self.validate(trial)

    def test_p95_uses_nearest_rank(self):
        self.assertEqual(replay.nearest_rank(list(range(1, 21)), 95), 19)


if __name__ == "__main__":
    unittest.main()
