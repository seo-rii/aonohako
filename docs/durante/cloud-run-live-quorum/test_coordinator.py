import gzip
import json
from pathlib import Path
import shutil
import tempfile
from statistics import median
import unittest

from coordinator import AC, HERE, NATIVE, PROBES, TLE, WA, body_digest, digest, export_reference, originals, run_fleet
from replay import replay


class CoordinatorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = json.loads((HERE / "registration.json").read_bytes())
        fixed = export_reference(PROBES)
        probes = {k: [median(samples)] * 3 for k, samples in zip(fixed["control_keys"], fixed["reference"])}
        cls.groups = [probes] * 5
        cls.ids = [dict(service=f"host{i}", revision=f"revision{i}", instance_uuid=f"uuid{i}") for i in range(5)]

    def response(self, name, limit, req):
        row = originals()[name]
        raw = req.raw_limit_ms
        cpu = 50_123_000
        if limit == 1:
            status, output = TLE, row["solver_stdout"][:1]
            result = dict(status=status, reason="cpu time limit exceeded", verdict_source="cpu_time")
            cpu = raw * 1_000_000 + 10_000
        else:
            status, output = (AC if row["correct"] else WA), row["solver_stdout"]
            result = dict(status=status, exit_code=0, verdict_source="stdout")
        result.update(cpu_time_ns=cpu, cpu_accounting=dict(selected_source="wait_rusage", wait_target_ns=cpu))
        return self.ids[req.slot] | dict(case=name, rep=req.repetition, raw_limit_ms=raw, status=status,
              cpu_ns=cpu, reason=result.get("reason"), program_sha256=row["program_sha256"], input_sha256=row["input_sha256"],
              body_sha256=body_digest(name, raw), registered_body_sha256=row["body_sha256"], stdout=output,
              stdout_sha256=digest(output.encode()), result=result, elapsed_ns=8000)

    def test_actual_parent_request_body_digests_and_five_worker_verdicts(self):
        parent = json.loads((NATIVE / "registration.json").read_bytes())
        for row in parent["cases"]:
            self.assertEqual(body_digest(row["solver"] + "-2000", row["limit_ms"]), row["body_sha256"])
        rows = run_fleet(self.reg, self.groups, self.response, identities=self.ids)
        self.assertEqual([(r["case"], r["limit_ms"]) for r in rows], [(k, n) for k in originals() for n in (1, 80, 2000)])
        for row in rows:
            res = row["result"]
            correct = originals()[row["case"]]["correct"]
            self.assertEqual(res["status"], TLE if row["limit_ms"] == 1 else AC if correct else WA)
            self.assertEqual(res["within_limit"], row["limit_ms"] != 1)
            self.assertEqual(res["launches"], 6)
            self.assertEqual(res["elapsed_ns"], 48000)

    def test_incomplete_stdout_stale_identity_wrong_body_and_unknown_native_outcomes(self):
        def alter(name, limit, req):
            r = self.response(name, limit, req)
            if limit == 1:
                r["revision"] = "unregistered"
            elif limit == 80:
                r["body_sha256"] = r["registered_body_sha256"]
            elif originals()[name]["correct"]:
                r["result"]["status"] = r["status"] = "Runtime Error"
            else:
                r["result"]["stdout_truncated"] = True
            return r
        rows = run_fleet(self.reg, self.groups, alter, identities=self.ids)
        for row in rows:
            self.assertEqual(row["result"]["status"], "Unavailable")
            self.assertIsNone(row["result"]["within_limit"])
        self.assertEqual(rows[2]["result"]["native_status"], "Runtime Error")
        self.assertIn("stdout", rows[-1]["result"]["reason"])

    def test_unknown_completed_wrong_output_uses_the_actual_checker(self):
        def changed(name, limit, req):
            r = self.response(name, limit, req)
            if limit == 80:
                r["stdout"] = "another complete incorrect answer\n"
                r["stdout_sha256"] = digest(r["stdout"].encode())
                r["result"]["status"] = r["status"] = WA
            return r
        rows = run_fleet(self.reg, self.groups, changed, identities=self.ids)
        self.assertTrue(all(r["result"]["status"] == WA for r in rows if r["limit_ms"] == 80))
        for invalid in ([], [self.ids[0]] * 5):
            with self.assertRaises(ValueError):
                run_fleet(self.reg, self.groups, changed, identities=invalid)

    def test_conflicting_correctness_cannot_be_silently_combined(self):
        def ambiguous(name, limit, req):
            r = self.response(name, limit, req)
            if limit == 80 and req.repetition == 1:
                r["status"] = r["result"]["status"] = WA if r["status"] == AC else AC
            return r
        rows = run_fleet(self.reg, self.groups, ambiguous, identities=self.ids)
        self.assertTrue(all(r["result"]["status"] == "Unavailable" for r in rows if r["limit_ms"] == 80))
        self.assertTrue(all(r["result"]["within_limit"] is None for r in rows if r["limit_ms"] == 80))

    def test_replay_rejects_reordered_dispatch_even_with_updated_journal_checksum(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "evidence"
            shutil.copytree(HERE / "evidence", root)
            host = root / "h0"
            tape = host / "decisions.jsonl.gz"
            raw = gzip.decompress(tape.read_bytes())
            events = [json.loads(line) for line in raw.splitlines()]
            events[0]["rep"] += 1
            changed = b"".join((json.dumps(item) + "\n").encode() for item in events)
            tape.write_bytes(gzip.compress(changed, mtime=0))
            receipt = host / "cloud.json"
            cloud = json.loads(receipt.read_bytes())
            cloud["decision_journal_sha256"] = digest(changed)
            receipt.write_text(json.dumps(cloud))
            with self.assertRaisesRegex(AssertionError, "adaptive schedule"):
                replay(root)
            cloud["deleted_http"] = 200
            receipt.write_text(json.dumps(cloud))
            with self.assertRaisesRegex(ValueError, "deletion"):
                replay(root)


if __name__ == "__main__":
    unittest.main()
