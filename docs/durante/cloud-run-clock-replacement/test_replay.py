import gzip
import json
import unittest
from urllib.request import Request

from replay import HERE, INSTANCE, Wire, digest, placements, replay_wire


class ReplacementReplayTests(unittest.TestCase):
    def test_wire_rejects_changed_request_hash_and_epoch(self):
        request = Request("https://slot0.invalid/internal/clock-probes", data=b'{"slot":0}',
                          headers={INSTANCE: "a" * 32})
        row = dict(ordinal=1, scenario="warm-ac", slot=0, operation="probes",
                   method="POST", path="/internal/clock-probes", expected_instance="a" * 32,
                   raw_limit_ms=None, request_sha256=digest(request.data), elapsed_ns=123,
                   response_status=200, response_instance="a" * 32, content_type="application/json",
                   response_body="{}")
        for change, field in [({"request_sha256": digest(b"{}")}, "request_sha256"),
                              ({"expected_instance": "b" * 32}, "expected_instance"),
                              ({"slot": 1}, "slot")]:
            wire = Wire([row | change])
            wire.scenario = row["scenario"]
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                wire.open(0, request)

    def test_published_replacement_rejects_a_cross_epoch_receipt(self):
        evidence = HERE / "evidence"
        protocol = json.loads((HERE / "protocol.json").read_bytes())
        rows = list(map(json.loads, gzip.decompress((evidence / "streams.jsonl.gz").read_bytes()).splitlines()))
        recorded = json.loads((evidence / "decisions.json").read_bytes())
        conflict = next(r for r in rows if r["response_status"] == 412)
        # A stale response from the old process cannot stand in for the fresh
        # replacement's first authenticated native execution.
        new_call = next(r for r in rows if r["ordinal"] > conflict["ordinal"]
                        and r["operation"] == "execute" and r["slot"] == conflict["slot"])
        new_call["response_instance"] = conflict["expected_instance"]
        with self.assertRaisesRegex(ValueError, "instance"):
            replay_wire(protocol, rows, recorded)

    def test_old_revision_also_needs_a_deletion_receipt(self):
        evidence = HERE / "evidence"
        protocol = json.loads((HERE / "protocol.json").read_bytes())
        services = json.loads((evidence / "services.json").read_bytes())
        manifest = json.loads((evidence / "manifest.json").read_bytes())
        decisions = json.loads((evidence / "decisions.json").read_bytes())
        services[protocol["replace_slot"]]["revisions"][0]["deleted_http"] = 200
        with self.assertRaisesRegex(ValueError, "deletion"):
            placements(services, manifest, protocol, decisions)


if __name__ == "__main__":
    unittest.main()
