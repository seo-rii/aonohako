import copy
import unittest

from replay import HERE, read, verify_slots


class PairEnrollmentTests(unittest.TestCase):
    def setUp(self):
        self.reg = read(HERE / "registration.json")
        self.slots = read(HERE / "evidence/enrollment.json")
        self.cleanup = read(HERE / "evidence/cleanup.json")
        self.audit = read(HERE / "evidence/independent.json")

    def check(self, items):
        indices = {r["slot"] for r in items}
        names = {r["service"] for r in items}
        return verify_slots(self.reg, items, [r for r in self.cleanup if r["slot"] in indices],
                            [r for r in self.audit if r["service"] in names])

    def test_cannot_stop_before_cap_or_continue_beyond_a_pair(self):
        with self.assertRaisesRegex(ValueError, "before"):
            self.check(self.slots[:9])
        slots = copy.deepcopy(self.slots)
        slots[0]["cpu_model"] = self.reg["model"]
        self.assertEqual(self.check(slots[:9]), [0, 8])
        with self.assertRaisesRegex(ValueError, "continued"):
            self.check(slots)

    def test_absent_revision_cannot_be_claimed_without_independent_check(self):
        self.audit[0]["revision_http"] = 200
        with self.assertRaisesRegex(ValueError, "independent deletion"):
            self.check(self.slots)
