"""Regression tests for the managed panel's shared clock and evidence replay."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

import score


class CommonClockTest(unittest.TestCase):
    def test_includes_both_thirty_percent_boundaries(self):
        reference = {"one": 1_000}
        estimates = [((f"fleet-{time}",), {"one": time}) for time in (699, 700, 1300, 1301)]
        report = score.compare(reference, estimates, {"one": "example"})
        self.assertEqual(report["overall"]["within_30"], 2)
        self.assertEqual(report["overall"]["total"], 4)
        self.assertEqual([c["relative_error"] for c in report["comparisons"]], [-.301, -.3, .3, .301])

    def test_same_measurements_receive_same_price_for_any_case_or_language(self):
        names = ("jvm-rank-short", "pypy-bfs-long", "unseen-submission")
        languages = dict(zip(names, ("jvm", "pypy", "unseen-runtime")))
        report = score.compare(dict.fromkeys(names, 1_000), [(("a", "b", "c"), dict.fromkeys(names, 720))], languages)
        comparisons = report["comparisons"]
        self.assertEqual({r["case"] for r in comparisons}, set(names))
        self.assertTrue(all(r["cpu_ns"] == 720 and r["relative_error"] == -.28 for r in comparisons))
        self.assertEqual({r["within_30"] for r in report["by_language"].values()}, {1})

    def test_reporting_fleet_never_contributes_to_external_reference(self):
        # Pooling the 180 ns candidate with 100 ns GCE would move the target to
        # 140 ns, turning this true failure into a 28.6% pass.
        report = score.compare({"case": 100}, [(("h0", "h1", "h2"), {"case": 180})], {"case": "js"})
        self.assertEqual(report["overall"]["within_30"], 0)
        worst = report["overall"]["worst"]
        self.assertEqual((worst["reference_ns"], worst["cpu_ns"], worst["relative_error"]), (100, 180, .8))


class RegistrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registration = json.loads((score.HERE / "registration.json").read_bytes())

    def test_full_panel(self):
        score.validate_registration(self.registration)

    def test_missing_language_even_with_consistent_orders(self):
        reg = deepcopy(self.registration)
        removed = {c["case"] for c in reg["cases"] if c["language"] == "beam"}
        reg["cases"] = [c for c in reg["cases"] if c["case"] not in removed]
        for phase in reg["orders"]:
            reg["orders"][phase] = [pair for pair in reg["orders"][phase] if pair[0] not in removed]
        with self.assertRaises(ValueError):
            score.validate_registration(reg)

    def test_duplicate_problem_scale_with_same_grid_size(self):
        reg = deepcopy(self.registration)
        first = reg["cases"][0]
        another = next(c for c in reg["cases"] if c["language"] == first["language"] and c["scale"] != first["scale"])
        another.update(problem=first["problem"], scale=first["scale"])
        with self.assertRaises(ValueError):
            score.validate_registration(reg)

    def test_one_runtime_must_receive_identical_input_and_answer(self):
        for key in ("input_sha256", "stdout_sha256"):
            with self.subTest(key=key):
                reg = deepcopy(self.registration)
                reg["cases"][0][key] = "0" * 64
                with self.assertRaises(ValueError):
                    score.validate_registration(reg)

    def test_duplicate_repetition_even_with_expected_count(self):
        for phase in ("gce", "h2"):
            with self.subTest(phase=phase):
                reg = deepcopy(self.registration)
                schedule = reg["orders"][phase]
                schedule[1] = schedule[0]
                with self.assertRaises(ValueError):
                    score.validate_registration(reg)


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.directory = Path(scratch.name)
        self.registration = json.loads((score.HERE / "registration.json").read_bytes())
        cases = {c["case"]: c for c in self.registration["cases"]}
        self.identity = dict(instance_uuid="test-instance", runtime_sha256=dict.fromkeys(
            ("jvm", "beam", "pypy", "js"), "1" * 64), panel_sha256=self.registration["panel_sha256"])
        (self.directory / "identity.json").write_text(json.dumps(self.identity))
        self.rows = []
        for i, (case, rep) in enumerate(self.registration["orders"]["h0"], 1):
            row = {k: cases[case][k] for k in ("program_sha256", "input_sha256", "stdout_sha256")}
            row.update(self.identity)
            row.update(case=case, rep=rep, ordinal=i, executable_sha256="1" * 64, returncode=0,
                       user_ns=(rep + 1) * 1000, system_ns=1000, cpu_ns=(rep + 2) * 1000,
                       accounting="linux_wait4_child_user_plus_system_us")
            self.rows.append(row)

    def replay(self, rows):
        raw = b"".join(json.dumps(row).encode() + b"\n" for row in rows)
        (self.directory / "trials.jsonl").write_bytes(raw)
        identity, times, digest = score.series(self.directory, "h0", self.registration)
        self.assertEqual(identity, self.identity)
        self.assertEqual(digest, sha256(raw).hexdigest())
        return times

    def test_uses_all_three_fresh_runs(self):
        times = self.replay(self.rows)
        self.assertEqual(len(times), 60)
        self.assertEqual(set(times.values()), {3000})

    def test_damaged_or_mismatched_rows_fail_closed(self):
        first = self.rows[0]
        variants = [
            ("wrong order", [self.rows[1], self.rows[0], *self.rows[2:]]),
            ("truncated journal", self.rows[:-1]),
            ("duplicate repetition", [first, first, *self.rows[2:]]),
        ]
        for key, value in (
            ("instance_uuid", "other-worker"), ("executable_sha256", "wrong-runtime"),
            ("input_sha256", "wrong-input"), ("stdout_sha256", "wrong-answer"),
            ("accounting", "wall"), ("returncode", 17), ("cpu_ns", 0), ("cpu_ns", 7),
            ("user_ns", True),
        ):
            variants.append((key, [{**first, key: value}, *self.rows[1:]]))
        for reason, rows in variants:
            with self.subTest(reason=reason), self.assertRaises(ValueError):
                self.replay(rows)


if __name__ == "__main__":
    unittest.main()
