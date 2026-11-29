"""Keep external native references, diagnostic authority and eligibility distinct."""
import unittest

from observe_panel import environment, schedule
from replay_observe import prices, registration, summarize


class CoinObservations(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan, _ = registration(None)

    def test_counter_scope_and_pricing(self):
        p=self.plan
        report=dict(instructions=23,rep_bytes=3,latency_bound={"cycles_x16":176},memory_operand_bytes={"bytes":105})
        forecasts=prices(p,report)
        self.assertEqual(forecasts["public_prices"],12)
        self.assertAlmostEqual(forecasts["shared"],1_312_572.9702073713+11*0.11420801453290937+105*0.058124731279891394)
        for arm in p["arms"]:
            env=environment(p,arm)
            self.assertEqual(env["AONOHAKO_DURANTE_JUDGE_AUTO"],"off")
            self.assertEqual(env["AONOHAKO_DURANTE_LATENCY_BOUND"],"v1" if arm=="observe" else "off")
            self.assertEqual(env["AONOHAKO_DURANTE_MEMORY_OPERAND_BYTES"],env["AONOHAKO_DURANTE_LATENCY_BOUND"])

    def test_independent_control_and_missing_sample(self):
        p=self.plan
        paired={}
        for rep,cell,arm in schedule(p,"primary"):
            key=(*cell,rep,arm)
            r=dict(elapsed_ns=10,native_primary_ns=100 if arm=="native" else 120)
            if arm=="observe":
                r["forecast_ns"]=dict(shared=100,public_prices=160)
            paired[key]=r
        c=summarize(p,paired)
        self.assertEqual(c["overall"]["shared"]["within_20_percent"],12)
        self.assertEqual(c["overall"]["public_prices"]["within_20_percent"],0)
        first=c["cells"][0]
        self.assertEqual(first["signed_relative_error"]["shared"],0)
        self.assertAlmostEqual(first["relative_to_observation_primary"]["shared"],100/120-1)
        k=first["case"],first["solver"],1,"observe"
        paired[k].pop("forecast_ns")
        paired[k]["unavailable"]="incomplete report"
        c=summarize(p,paired)
        self.assertEqual((c["complete_cells"],c["observation_samples"]),(11,35))
        self.assertEqual(c["overall"]["shared"]["cases"],11)
        self.assertEqual(c["cells"][0]["unavailable_reasons"],["incomplete report"])
