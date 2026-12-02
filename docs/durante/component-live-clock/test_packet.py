import json
from pathlib import Path
import tarfile
import tempfile
import unittest

import packet


class ProductPacketTest(unittest.TestCase):
    def test_enrollment_keeps_identical_inputs_once_and_preserves_full_output(self):
        case = dict(program=b"process.stdout.write('42\\n')", input=b"1\n", expected=b"42\n",
                    language="JAVASCRIPT", source_name="Main.js", entry_point="Main.js")
        cases = {f"case-{n:02}": dict(case) for n in range(32)}
        with tempfile.TemporaryDirectory() as scratch:
            directory = Path(scratch)
            bundle = directory / "targets.tar.gz"
            packet.write_packet(cases, bundle)
            registration = dict(cases=packet.case_manifest(cases), case_order=sorted(cases),
                                targets_sha256=packet.digest(bundle.read_bytes()))
            (directory / "registration.json").write_text(json.dumps(registration))
            self.assertEqual(packet.read_packet(directory), cases)
            with tarfile.open(bundle) as archive:
                self.assertEqual(len(archive.getmembers()), 3)
        body = packet.execute_request("case-00", case, [])
        self.assertEqual(body["limits"]["output_bytes"], 2 << 20)
        self.assertEqual(body["capture_limits"]["stdout_bytes"], 2 << 20)

    def test_compile_artifact_must_retain_script_bytes(self):
        case = dict(program=b"42\n", language="JAVASCRIPT", source_name="Main.js")
        actual = packet.compile_request(case)["sources"]
        self.assertEqual(packet.artifact_digests(case, actual), {"Main.js": packet.digest(case["program"])})
        actual[0]["data_b64"] = "eA=="
        with self.assertRaisesRegex(ValueError, "unexpected"):
            packet.artifact_digests(case, actual)
