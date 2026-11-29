"""Keep the native agreement and continuation gates tied to the registered test."""
import json
import unittest

from prepare_size import read, roles
from replay_size import AC, TLE, target_cell


def sample(verdict, route):
    return dict(verdict=verdict, route=route, version=1 if route == "confirmed" else None, virtual_ns=None)


class SizeQualification(unittest.TestCase):
    def test_mixed_cell_requires_confirmation_even_if_direct_matches_one_native(self):
        pair = dict(native=sample(AC, "native"), baseline=sample(TLE, "native"), candidate=sample(AC, "direct"))
        _, failures = target_cell([pair] * 3)
        self.assertIn("direct verdict on mixed native controls", failures)
        pair["candidate"] = sample(AC, "confirmed")
        report, failures = target_cell([pair] * 3)
        self.assertEqual(failures, [])
        self.assertEqual(report["paired_disagreements"], {"native": 0, "baseline": 3})

    def test_large_block8_requires_confirmed_timeout(self):
        pair = dict(native=sample(TLE, "native"), baseline=sample(TLE, "native"), candidate=sample(TLE, "direct"))
        _, failures = target_cell([pair] * 3, expected_slow=True)
        self.assertTrue(failures)
        pair["candidate"] = sample(TLE, "confirmed")
        self.assertEqual(target_cell([pair] * 3, expected_slow=True)[1], [])

    def test_roles_add_three_scopes_to_the_original_14(self):
        for role, original in read("reference_roles.json").items():
            with self.subTest(role=role):
                public = role == "controller"
                new = json.loads(roles(json.dumps(original).encode(), read("cases.json"), public))
                name = "AONOHAKO_DURANTE_JUDGE_CASES"
                before = json.loads(original[name])
                after = json.loads(new[name])
                self.assertEqual(before["cases"], after["cases"][:14])
                self.assertEqual(len(after["cases"]), 17)
                self.assertEqual(after["schema"], before["schema"])
                self.assertEqual(dict(original, **{name: new[name]}), new)
                for row in after["cases"][14:]:
                    self.assertEqual(row["time_ms"], 39)
                    self.assertEqual(row.get("confirm_completed_cpu"), True if public else None)
