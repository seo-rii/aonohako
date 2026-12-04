import gzip
import json
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest

from build import add_files
from plan import ENTRY_ARTIFACT, SOURCES_PER_LANGUAGE, TARGETS, build_packet, packet, packet_cases, verify_packet
from replay import live_replay, local_ordinary, score_clock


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
