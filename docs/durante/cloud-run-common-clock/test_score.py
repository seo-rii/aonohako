import unittest
from score import checked_samples, summarize, score
from register import PHASES, order_for


def fixture():
    c = dict(case="test",language="CPP20",program_sha256="elf",stdout_sha256="answer",input_sha256="stdin")
    reg = dict(cases=[c],panel_sha256="panel",orders={p:order_for(p,["test"]) for p in PHASES})
    evidence = {}
    for i,p in enumerate(PHASES):
        ident = dict(instance_uuid=p,service="s"+p,revision="r"+p,panel_sha256="panel")
        ns=1000 if i==0 else 10
        rows=[dict(**ident,**c,rep=r,user_ns=ns,system_ns=0,cpu_ns=ns,executable_sha256="elf",returncode=0,elapsed_ns=ns) for r in range(7)]
        evidence[p]=(ident,rows)
    return reg,evidence


class ScoreTest(unittest.TestCase):
    def test_heldout_and_all_or_nothing(self):
        reg,e=fixture()
        result=score(reg,e)
        methods=result["quartets"][0]["methods"]
        self.assertTrue(result["cross_instance"]["triple"]["passed"])
        self.assertEqual(methods["single"]["overall"]["within_30"],21)
        self.assertEqual(methods["triple"]["overall"]["within_30"],6)
        self.assertEqual(methods["triple"]["overall"]["worst_error"],99)
        self.assertFalse(methods["triple"]["overall"]["passed"])
        self.assertEqual(methods["triple"]["overall"]["worst"]["reference_ns"],10)

    def test_reject_mixed_process_or_incomplete_schedule(self):
        reg,e=fixture()
        e["h0"][1][0]["instance_uuid"]="restarted"
        with self.assertRaises(ValueError):
            checked_samples(reg,e)
        del e["h0"]
        with self.assertRaises(ValueError):
            checked_samples(reg,e)

    def test_inclusive_endpoints(self):
        s=summarize([dict(ns=n,reference_ns=100) for n in (69,70,130,131)])
        self.assertEqual(s["within_30"],2)
        self.assertEqual(s["deadline_disagreements"]["130"],1)
