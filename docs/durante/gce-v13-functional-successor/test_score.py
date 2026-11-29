import copy
import io
import json
import tarfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from prepare_successor import HERE, case_index, derive, encode, load
from replay_pilot import check_registration, receipt_route
from replay_shared import AC, TLE, WA, main
from replay_successor import REGISTRATION
from score_successor import layout_comparison, score


class SuccessorGates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = load(HERE / "protocol.json")
        reg = load(HERE / "registration.json")
        cls.plan, cls.parent = derive({k: reg["payload"]["bin/" + k] for k in cls.spec["solver_names"]})
        cls.defaults = {}
        for k, ms, fast, slow, verdict in cls.spec["legacy_controls"]:
            cls.defaults[k, slow, ms, "correct"] = ("confirmed", verdict)
        for c in cls.spec["routing_controls"]:
            cls.defaults[tuple(c)] = ("native", AC)

    def setUp(self):
        self.pairs = {}
        for cell in self.plan["protocol"]["cells"]:
            r, v = self.defaults.get(tuple(cell), ("direct", WA if cell[3] == "wrong" else AC))
            for boot in ("primary", "repeat"):
                for rep in range(3):
                    def row(route):
                        return dict(route=route, verdict=v, first_cpu_ns=4 if route == "confirmed" else None,
                                    final_cpu_ns=11, elapsed_ns=21)
                    self.pairs[boot, rep, *cell] = dict(candidate=row(r), native=row("native"))

    def test_registration_and_compact_fixtures(self):
        self.assertEqual(case_index(self.plan), load(HERE / "cases.json"))
        check_registration(HERE, REGISTRATION, None, self.plan, self.parent, generated_plan=encode(self.plan))
        self.assertGreater(len(encode(self.plan)), 1_600_000)
        self.assertTrue(score(self.plan, self.pairs)["passes"])

    def test_fast_direct_on_mixed_native_fails(self):
        row = self.pairs["repeat", 1, "permuted", "pointer", 48, "correct"]
        row["native"]["verdict"] = TLE
        self.assertFalse(score(self.plan, self.pairs)["passes"])

    def test_confirmed_mixed_control_is_reported(self):
        for k,p in self.pairs.items():
            if k[2:] == ("permuted", "pointer", 48, "correct"):
                p["candidate"].update(route="confirmed", first_cpu_ns=4)
        self.pairs["repeat", 1, "permuted", "pointer", 48, "correct"]["native"]["verdict"] = TLE
        result = score(self.plan, self.pairs)
        self.assertTrue(result["passes"])
        self.assertEqual(sum(len(case["disagreements"]) for case in result["cases"]), 1)

    def test_lower_limit_wrong_submissions_that_time_out_do_not_qualify(self):
        for k,p in self.pairs.items():
            if k[2:] == ("linear", "binary_lifting", 24, "wrong"):
                for r in p.values():
                    r["verdict"] = TLE
                p["candidate"].update(route="confirmed", first_cpu_ns=4)
        self.assertFalse(score(self.plan, self.pairs)["passes"])

    def test_regression_in_prior_or_excluded_routes_fails(self):
        for k in [("primary", 1, "20011", "radix", 22, "correct"),
                  ("repeat", 0, "linear", "binary_lifting", 96, "unregistered")]:
            with self.subTest(case=k):
                pairs = dict(self.pairs)
                p = copy.deepcopy(pairs[k])
                p["candidate"].update(route="confirmed", first_cpu_ns=4)
                pairs[k] = p
                self.assertFalse(score(self.plan, pairs)["passes"])

    def test_layout_comparison_omits_censored_cpu_and_prefix_counts(self):
        self.pairs["repeat", 1, "permuted", "pointer", 96, "correct"]["native"]["verdict"] = TLE
        counts = [dict(input=key, solver="pointer", limit_ms=96, observation=kind, trials=6,
                       median_instruction_plus_rep=12) for key,kind in (("linear", "complete"),
                                                                        ("permuted", "crossing_prefix"))]
        summary = layout_comparison(["pointer"], self.pairs, counts)["pointer"]
        self.assertIsNone(summary["permuted_over_linear_native_cpu"])
        self.assertIsNone(summary["permuted_over_linear_work"])
        self.assertEqual(summary["linear"]["completed_work_median"], 12)

    def test_native_timeout_preserves_and_validates_partial_oracle_output(self):
        cell = ["permuted", "pointer", 96, "correct"]
        with tarfile.open(HERE / "evidence/primary.tar.gz") as source:
            rows = map(json.loads, source.extractfile("output/trials.jsonl"))
            traces = map(json.loads, source.extractfile("output/exec-trace.txt"))
            row, (_, events) = next((r, t) for r, t in zip(rows, traces, strict=True)
                                    if r["cell"] == cell and r["arm"] == "native")
        result, prefix = row["result"], row["stdout"]
        self.assertTrue(0 < len(prefix) < len(self.plan["inputs"]["permuted"]["expected_stdout"]))
        self.assertEqual(receipt_route(self.plan, cell, "native", result, prefix, events,
                                      allow_timeout_prefix=True)["verdict"], TLE)
        with self.assertRaisesRegex(ValueError, "solver output"):
            receipt_route(self.plan, cell, "native", result, prefix + "invalid", events, allow_timeout_prefix=True)

    def test_failed_gate_emits_no_role_bytes(self):
        failed = dict(passes=False)
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "results.json").write_text(json.dumps(failed))
            for role in ("controller", "worker"):
                with patch("sys.argv", ["replay", "--" + role + "-env"]), redirect_stdout(io.StringIO()) as stdout:
                    with self.assertRaisesRegex(ValueError, "preregistered gate"):
                        main(folder, lambda _: (failed, {role: b"forbidden"}))
                self.assertEqual(stdout.getvalue(), "")
