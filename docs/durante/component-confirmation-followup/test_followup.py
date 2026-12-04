import gzip
import json
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from build import add_files
from plan import ENTRY_ARTIFACT, SOURCES_PER_LANGUAGE, TARGETS, build_packet, packet, packet_cases, plan_data, verify_packet
from replay import live_replay, local_ordinary, replay, score_clock, verify_registration


def synthetic_export(root, suite):
    data = root / "export"
    data.mkdir()
    source_receipts, registered = {}, []
    archive = root / "artifacts.tar.gz"
    with tarfile.open(archive, "w:gz") as out:
        for language, count in TARGETS[suite].items():
            sources = SOURCES_PER_LANGUAGE[suite]
            for i in range(sources):
                source = f"{language}-{i}"
                digest = packet.digest(source.encode())
                files = {ENTRY_ARTIFACT[language]: source.encode()}
                add_files(out, digest, files)
                source_receipts[digest] = dict(
                    language=language, source=source,
                    artifact_sha256={k: packet.digest(v) for k, v in files.items()})
                for n in range(1, count // sources + 1):
                    case = f"{suite}-{source.lower()}-{n}"
                    payload, answer = (case + "\n").encode(), f"{n}\n".encode()
                    (data / (case + ".in")).write_bytes(payload)
                    (data / (case + ".out")).write_bytes(answer)
                    registered.append(dict(case_id=case, language=language, problem=source, source=source, variant=n,
                                           source_sha256=digest, stdin_sha256=packet.digest(payload),
                                           stdout_sha256=packet.digest(answer)))
    (data / "manifest.json").write_bytes(packet.pretty(dict(cases=registered)))
    receipt = root / "build.json"
    receipt.write_bytes(packet.pretty(dict(artifact_archive_sha256=packet.digest(archive.read_bytes()),
                                          sources=source_receipts)))
    return data, archive, receipt


def accepted(stdout, cpu):
    result = dict(
        status="Accepted", verdict_source="stdout", exit_code=0, stdout=stdout, cpu_time_ns=cpu,
        cpu_accounting=dict(selected_source="wait_rusage", wait_target_ns=cpu,
                            wait_user_ns=cpu, wait_system_ns=1, rusage_baseline_ns=1))
    return b"event: result\ndata: " + json.dumps(result).encode() + b"\n\n"


class FollowupTests(unittest.TestCase):
    def test_exact_packets_for_both_suites(self):
        for suite, expected_count in (("runtime-matrix", 90), ("native-sensitivity", 48)):
            with self.subTest(suite=suite), TemporaryDirectory() as temp:
                root = Path(temp)
                out = root / "packet"
                data, artifacts, receipt = synthetic_export(root, suite)
                build_packet(suite, data, artifacts, receipt, out)
                self.assertEqual(verify_packet(out), (suite, expected_count))
                _, rows = packet_cases(out)
                file = out / (rows[0]["case_id"] + ".json.gz")
                file.write_bytes(gzip.compress(gzip.decompress(file.read_bytes()) + b"\n"))
                with self.assertRaisesRegex(ValueError, "wire digest"):
                    verify_packet(out)

    def test_clock_gate_counts_missing_and_keeps_exact_boundaries(self):
        cases = [dict(case_id=f"case-{i}", language="CPP20", request_sha256=str(i)) for i in range(3)]
        observations = [
            dict(case_id="case-0", request_sha256="0", gce_samples_ns=[1_000_000] * 7, startup_valid=True,
                 startup_ns=11_000_000),
            dict(case_id="case-1", request_sha256="1", gce_samples_ns=[100_000_000] * 7, startup_valid=True,
                 startup_ns=[260_000_001, 2], ordinary_valid=True, ordinary_ns=130_000_000),
        ]
        result = score_clock(cases, observations)
        counts = result["summaries"]["all"]
        self.assertEqual((counts["startup"]["enrolled"], counts["startup"]["available"],
                          counts["startup"]["passed"]), (3, 2, 1))
        self.assertTrue(result["cases"]["case-0"]["startup"]["within_absolute"])
        self.assertFalse(result["cases"]["case-0"]["startup"]["within_relative"])
        self.assertFalse(result["cases"]["case-1"]["startup"]["passed"])
        self.assertTrue(result["cases"]["case-1"]["ordinary"]["within_relative"])

    def test_registration_must_match_schedule_gate_and_first_execute(self):
        plan = plan_data("native-sensitivity", ["native-sensitivity-example"], b"manifest")
        gate = dict(absolute_error_ns=10_000_000, relative_error=[3, 10], combination="or",
                    include_endpoints=True, required_valid_inputs=1)
        ordinary = dict(clock="unmodified wait_target_ns", execute_attempt=1, slot=0)
        registration = dict(plan, gate=gate, direct_ordinary=ordinary, workers=5, launches_per_worker=3,
                            raw_watchdog_ms=20_000, profile="standard-v1", clock="component-startup-v1")
        verify_registration(plan, registration)
        for changes, error in (
            (dict(gce_schedule_sha256="different"), "request plan"),
            (dict(gate=dict(gate, relative_error=[1, 100])), "acceptance gate"),
            (dict(gate=dict(gate, absolute_error_ns=1)), "acceptance gate"),
            (dict(gate=dict(gate, include_endpoints=False)), "acceptance gate"),
            (dict(gate=dict(gate, required_valid_inputs=2)), "acceptance gate"),
            (dict(direct_ordinary=dict(ordinary, execute_attempt=3)), "ordinary comparator"),
            (dict(direct_ordinary=dict(ordinary, slot=4)), "ordinary comparator"),
        ):
            with (
                self.subTest(changes=changes),
                patch("replay.packet_cases", return_value=(plan, [])),
                patch("replay.read_json", return_value=dict(registration, **changes)),
                patch("replay.verify_evidence") as verify_evidence,
            ):
                with self.assertRaisesRegex(ValueError, error):
                    replay(Path("packet"), Path("registration.json"), Path("evidence"))
                verify_evidence.assert_not_called()

    def test_local_ordinary_checks_bound_request_response_and_oracle(self):
        data = accepted("ok\n", 100)
        cases = [dict(case_id=f"case-{i}", language="CPP20", request_sha256=str(i),
                      expected_sha256=packet.digest(b"ok\n")) for i in range(3)]
        row = dict(case_id="case-0", request_sha256="0", http_status=200, response_body=data.decode(),
                   response_sha256=packet.digest(data))
        common = live_replay().common
        replayed = local_ordinary(cases, [row, dict(case_id="case-1", request_sha256="1", http_status=429)], common)
        self.assertEqual(replayed["summaries"]["all"], dict(enrolled=3, accepted=1, unavailable=2))
        self.assertEqual(replayed["cases"]["case-2"]["reason"], "missing")
        with self.assertRaisesRegex(ValueError, "request digest"):
            local_ordinary(cases, [dict(row, request_sha256="other")], common)
        with self.assertRaisesRegex(ValueError, "response digest"):
            local_ordinary(cases, [dict(row, response_body="tampered")], common)
        with self.assertRaises(AssertionError):
            local_ordinary([dict(cases[0], expected_sha256=packet.digest(b"different"))], [row], common)


if __name__ == "__main__":
    unittest.main()
