from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from prepare_integrated import HERE, PRIOR, derive, encode, load
from replay_completed import main
from replay_integrated import REGISTRATION, joint
from replay_pilot import check_registration


class IntegratedControllerTests(unittest.TestCase):
    def test_plan_and_every_public_body_match_registration(self):
        plan, parent = derive()
        _, reg = check_registration(HERE, REGISTRATION, None, plan, parent, generated_plan=encode(plan))
        self.assertEqual(reg["request_sha256"], parent["request_sha256"])
        self.assertEqual(len(reg["request_sha256"]), 54)
        self.assertEqual(reg["expected_rows"], {".": 486})
        self.assertEqual(reg["payload"].keys(), parent["payload"].keys())
        self.assertEqual({k for k,v in reg["payload"].items() if parent["payload"][k] != v}, {"controller", "plan.json"})
        self.assertEqual(plan["protocol"]["controller_sha256"], load(HERE / "protocol.json")["controller"]["sha256"])

    def test_either_failed_boot_pair_withholds_both_role_files(self):
        for previous, current in ((False, True), (True, False), (False, False)):
            with self.subTest(previous=previous, current=current), TemporaryDirectory() as temp:
                result = joint({"passes": previous}, {"passes": current})
                folder = Path(temp)
                (folder / "results.json").write_text(json.dumps(result))
                for role in ("controller", "worker"):
                    with patch("sys.argv", ["verify", "--" + role + "-env"]), redirect_stdout(StringIO()) as out:
                        with self.assertRaisesRegex(ValueError, "preregistered gate"):
                            main(folder, lambda _: (result, {role: b"invalid"}))
                    self.assertEqual(out.getvalue(), "")

    def test_original_success_is_preserved_as_a_separate_result(self):
        original = load(PRIOR / "results.json")
        self.assertTrue(original["passes"])
        failed = {"passes": False, "control_failures": ["stable mismatch"]}
        self.assertEqual(joint(original, failed), {"passes": False, "previous_passes": True, "integrated": failed})


if __name__ == "__main__":
    unittest.main()
