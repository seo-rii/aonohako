"""Prove the fresh-enrollment and paired-affinity scoring gates reject incomplete evidence."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

import evaluate as ev


class GateTest(unittest.TestCase):
    def setUp(self):
        self.reg = {"batch_size": 4, "max_placements": 12, "min_exact_matches": 2, "cpu_model": "target"}

    def test_stops_only_at_first_completed_eligible_wave_or_cap(self):
        self.assertTrue(ev.inventory_gate(["other", "target", "other", "target"], self.reg))
        self.assertTrue(ev.inventory_gate(["target"] + ["other"] * 5 + ["target", "other"], self.reg))
        self.assertFalse(ev.inventory_gate(["other"] * 11 + ["target"], self.reg))
        for invalid in ([], ["target"] * 2, ["other"] * 4, ["target"] * 8, ["other"] * 16):
            with self.subTest(models=invalid), self.assertRaises(ValueError):
                ev.inventory_gate(invalid, self.reg)

    def test_exact_inclusive_limit_and_no_data(self):
        rows = [dict(host="h0", case="case", raw_cpu_ns=120, estimated_ns=100 + error,
                     reference_ns=100, scaled_error=Fraction(error, 100)) for error in (-31, -30, 30, 31)]
        r = ev.summarize(rows, "scaled_error")
        self.assertEqual((r["total"], r["within_30"], r["passed"]), (4, 2, False))
        self.assertIsNone(ev.summarize([], "scaled_error")["passed"])


class PairedReceiptTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = json.loads((ev.HERE / "registration.json").read_bytes())
        cls.cases = {r["case"]: r for r in cls.reg["cases"]}
        cls.identity = dict(affinity=[1, 3], instance_uuid="vm", service="svc", revision="rev",
                            guest_sha256="g", native_guest_sha256="n", cpu_model="model",
                            accounting="linux_wait4_child_user_plus_system_us", runtime_versions={},
                            runtime_sha256={r["language"]: r["language"] for r in cls.cases.values()},
                            panel_sha256=cls.reg["panel_sha256"], affinity_guest_sha256=cls.reg["affinity_guest_sha256"])
        cls.schedule = cls.reg["orders"]["h0"]
        cls.rows = []
        for ordinal, (name, rep, mode) in enumerate(cls.schedule, 1):
            case = cls.cases[name]
            row = {k: case[k] for k in ("program_sha256", "input_sha256", "stdout_sha256")}
            cpu = (10 if mode == "default" else 30) + rep
            row.update(cls.identity)
            row.update(case=name, rep=rep, mode=mode, ordinal=ordinal, executable_sha256=case["language"],
                       launch_affinity=[1, 3] if mode == "default" else [1],
                       elapsed_ns=50, returncode=0, user_ns=cpu - 1, system_ns=1, cpu_ns=cpu)
            cls.rows.append(row)

    def test_modes_keep_separate_three_run_medians(self):
        result = ev.cpu_medians(self.identity, self.rows, self.schedule, self.cases)
        for mode, median_cpu in (("default", 11), ("single", 31)):
            self.assertEqual(set(result[mode]), set(self.cases))
            self.assertEqual(set(result[mode].values()), {median_cpu})

    def test_rejects_wrong_effective_mask_and_incomplete_or_misidentified_pairs(self):
        for mode in ev.MODES:
            i = next(i for i, r in enumerate(self.rows) if r["mode"] == mode)
            for field, value in (("launch_affinity", [3]), ("rep", 4), ("mode", "other"), ("program_sha256", "bad"),
                                 ("affinity", [3, 1]), ("affinity_guest_sha256", "other"), ("cpu_ns", 0)):
                changed = list(self.rows)
                changed[i] = {**changed[i], field: value}
                with self.subTest(mode=mode, field=field), self.assertRaises(ValueError):
                    ev.cpu_medians(self.identity, changed, self.schedule, self.cases)
        with self.assertRaises(ValueError):
            ev.cpu_medians(self.identity, self.rows[:-1], self.schedule, self.cases)

    def test_requires_frozen_bootstrap_fresh_infrastructure_and_verified_deletion(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "h0"
            root.mkdir()
            identity_data = json.dumps(self.identity).encode()
            raw = b"".join(json.dumps(r).encode() + b"\n" for r in self.rows)
            (root / "identity.json").write_bytes(identity_data)
            (root / "trials.jsonl").write_bytes(raw)
            cloud = dict(phase="h0", frozen_commit=ev.FREEZE, registration_sha256=ev.REGISTRATION, project="hancomac",
                         region=self.reg["region"], image=self.reg["image"], archive_sha256=self.reg["payload_sha256"],
                         bootstrap_sha256=self.reg["bootstrap_sha256"], affinity_guest_sha256=self.reg["affinity_guest_sha256"],
                         runtime_bundle_sha256=self.reg["runtime_bundle_sha256"], deleted_http=404, public_invoker=False,
                         service="svc", revision="rev", service_uid="sid", revision_uid="rid",
                         identity_sha256=sha256(identity_data).hexdigest(), journal_sha256=sha256(raw).hexdigest(),
                         rows=360, unauthenticated_status=403,
                         settings=dict(cpu="1000m", concurrency=1, max_instances=1, gen2=True, startup_cpu_boost=False))
            def run(envelope, seen):
                (root / "cloud.json").write_text(json.dumps(envelope))
                return ev.verify_host(root, self.reg, self.identity, seen, self.cases)
            seen = set()
            self.assertEqual(run(cloud, seen)[0], self.identity)
            with self.assertRaises(ValueError):
                run(cloud, seen)
            for field, value in (("deleted_http", 200), ("bootstrap_sha256", "bad"), ("identity_sha256", "bad"),
                                 ("journal_sha256", "bad"), ("service_uid", "")):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    run(dict(cloud, **{field: value}), set())
            bad = deepcopy(cloud)
            bad["settings"]["max_instances"] = 2
            with self.assertRaises(ValueError):
                run(bad, set())


if __name__ == "__main__":
    unittest.main()
