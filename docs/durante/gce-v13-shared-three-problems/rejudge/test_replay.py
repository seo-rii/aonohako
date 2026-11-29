import unittest

from replay import study


def observation(digest, route, verdict="Accepted", control="Accepted", first=None):
    if first is None and route == "confirmed":
        first = 17
    baseline = dict(route="native", verdict=control, first_cpu_ns=None, final_cpu_ns=13, elapsed_ns=55)
    candidate = dict(route=route, verdict=verdict, first_cpu_ns=first, final_cpu_ns=22, elapsed_ns=70)
    return digest, route != "native", dict(native=baseline, candidate=candidate)


class RejudgeStudy(unittest.TestCase):
    def test_one_two_three_and_one_boot_per_history(self):
        trial = observation("same-body", "confirmed")
        excluded = observation("other-problem", "native")
        result = study({"primary": [trial, excluded] * 3, "repeat": [trial, excluded] * 3})
        for boot in result["boots"].values():
            for i, row in enumerate(boot["scenarios"], 1):
                self.assertEqual((row["proposed_hits"], row["first_visits"], row["excluded_native"]), (i - 1, 1, i))
                self.assertEqual(row["stable_first_cpu_ns_on_confirmed_hits"], 17 * (i - 1))
                self.assertEqual(row["candidate_first_cpu_ns"] + row["candidate_final_cpu_ns"], 39 * i)
                self.assertEqual(row["independent_native_cpu_ns"], 13 * i)

    def test_exact_body_change_is_a_miss(self):
        events = [observation(key, "confirmed") for key in ("a", "changed-expected-stdout", "changed-deadline", "a")]
        row = study({"primary": events})["boots"]["primary"]["scenarios"][-1]
        self.assertEqual((row["first_visits"], row["proposed_hits"]), (3, 1))

    def test_direct_after_confirmed_tracks_changed_route_and_zeroes_entire_key(self):
        events = [observation("one", route) for route in ("confirmed", "direct", "confirmed")]
        result = study({"primary": events})
        row = result["boots"]["primary"]["scenarios"][-1]
        self.assertEqual((row["unstable_hits"], row["hits_with_direct_route"], row["proposed_hits"]), (2, 1, 2))
        self.assertEqual(row["observed_first_cpu_ns_on_confirmed_hits"], 17)
        self.assertEqual(row["stable_first_cpu_ns_on_confirmed_hits"], 0)
        self.assertEqual(result["unstable"]["one"]["routes"], ["confirmed", "direct"])

    def test_later_confirmation_cannot_change_previous_decisions(self):
        events = [observation("one", route) for route in ("direct", "confirmed", "direct")]
        a, b, c = study({"primary": events})["boots"]["primary"]["by_visit"]
        self.assertEqual([r["proposed_hits"] for r in (a, b, c)], [0, 0, 1])
        self.assertEqual(b["repeat_without_hint"], 1)

    def test_mixed_native_in_other_boot_excludes_potential_first_cpu(self):
        trial = observation("one", "confirmed")
        result = study({"primary": [trial, trial], "repeat": [observation("one", "confirmed", control="Time Limit Exceeded")]})
        row = result["boots"]["primary"]["scenarios"][1]
        self.assertEqual(row["proposed_hits"], 1)
        self.assertEqual(row["observed_first_cpu_ns_on_confirmed_hits"], 17)
        self.assertEqual(row["stable_first_cpu_ns_on_confirmed_hits"], 0)

    def test_rejects_missing_first_cpu_and_instrumented_negative_controls(self):
        with self.assertRaisesRegex(ValueError, "first-attempt"):
            study({"primary": [observation("one", "confirmed", first=0)]})
        key, _, pair = observation("unknown", "direct")
        with self.assertRaisesRegex(ValueError, "excluded"):
            study({"primary": [(key, False, pair)]})


if __name__ == "__main__":
    unittest.main()
