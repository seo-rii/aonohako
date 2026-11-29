import unittest
from unittest.mock import patch

from replay import RE, exit_clock, exit_confirmation, load, HERE, REGISTRATION, sha
from exit_panel import environment_for


class ExitPanelTest(unittest.TestCase):
    def test_native_and_two_enrolled_role_selections(self):
        with patch("exit_panel.prior_environment", side_effect=lambda operator, plan, arm, public: (arm, public)):
            for public in (True, False):
                self.assertEqual(environment_for({}, {}, "native", public), ("native", public))
                self.assertEqual(environment_for({}, {}, "baseline", public), ("candidate", public))
                self.assertEqual(environment_for({}, {}, "candidate", public), ("candidate", public))

    def test_failure_uses_raw_cpu_even_if_terminal_counters_are_unavailable(self):
        clock = dict(version=1, metric="model_weighted_nanoseconds_v1", model_binding="model",
                     state="unavailable", budget=96_000_000)
        meta = dict(version=3, reason="nonzero_exit_cpu_exceeds_nominal", measured_verdict=RE, measured_exit_code=1,
                    termination_source="exit_code", nominal_time_ns=96_000_000, raw_cpu_time_ns=96_000_001, clock=clock)
        self.assertEqual(exit_confirmation(meta, {"binding":"model"}, 96, 2000), 96_000_001)
        for k, v in (("raw_cpu_time_ns",96_000_000),("measured_exit_code",0),("termination_source","stdout")):
            with self.subTest(field=k), self.assertRaises((ValueError, RuntimeError)):
                exit_confirmation(dict(meta, **{k:v}), {"binding":"model"}, 96, 2000)
        for mutation in ({"state":"observed","progress":{"instructions":1,"movs_bytes":0,"stos_bytes":0,"overflow_mask":1}},
                         {"progress":{}}, {"model_binding":"other"}):
            with self.subTest(clock=mutation), self.assertRaises((ValueError, RuntimeError)):
                exit_clock(dict(clock, **mutation), "model", 96)

    def test_original_and_corrected_roles_and_watchdogs_have_identical_bytes(self):
        before = load(HERE.parent / "gce-v13-connectivity-64ms" / "registration.json")
        reg = load(HERE / "registration.json")
        self.assertEqual(sha((HERE/"registration.json").read_bytes()), REGISTRATION)
        for name in ("controller-env.json","worker-env.json","baseline-controller-env.json","controller"):
            self.assertEqual(reg["payload"][name], before["payload"][name])
        self.assertNotEqual(reg["payload"]["bin/re-controller"], reg["payload"]["controller"])


if __name__ == "__main__":
    unittest.main()
