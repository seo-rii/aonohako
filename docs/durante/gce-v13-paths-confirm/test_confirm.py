import unittest

from replay_confirm import attempts, ordinary, registered, schedule


class OrdinaryGraphConfirmation(unittest.TestCase):
    def test_equal_ordinary_bodies_are_independent_of_price(self):
        plan,_,_=registered(None)
        artifact=dict(name="Main",mode="exec",data_b64="AA==")
        for phase in ("primary","repeat"):
            by_group={}
            jobs=list(schedule(plan,phase))
            self.assertEqual(len(jobs),36)
            for rep,cell,arm in jobs:
                body=ordinary(plan,cell,artifact)
                self.assertFalse(any(k.startswith("work_measurement") for k in body))
                by_group.setdefault((rep,*cell),{})[arm]=body
            for arms in by_group.values():
                self.assertEqual(arms["native"],arms["old"])
                self.assertEqual(arms["native"],arms["corrected"])

    def test_trace_distinguishes_an_independent_native_attempt(self):
        def event(binary,pid,cpu=1):
            return f"Main-{pid} [{cpu:03}] ... sched_process_exec: filename={binary} pid={pid} old_pid={pid}"
        first=[event("/opt/durante/server",123),event("/opt/durante/dynamorio/bin64/drrun",123),
               event("/opt/durante/dynamorio/lib64/release/libdynamorio.so",123)]
        second=[event("/opt/durante/server",124),event("/var/tmp/box/Main",124)]
        self.assertEqual(attempts(first+second),["measured","native"])
        with self.assertRaises(ValueError):
            attempts(first+[s.replace("124","123") for s in second])
        with self.assertRaises(ValueError):
            attempts([event("/opt/durante/server",124,0),second[1]])

    def test_registered_clock_prices_bind_to_different_models(self):
        plan,_,_=registered(None)
        self.assertEqual(plan["models"]["corrected"]["price"],"444139/1000000")
        self.assertEqual(plan["models"]["old"]["price"],"26018000/78088377")
        self.assertNotEqual(plan["models"]["corrected"]["binding"],plan["models"]["old"]["binding"])


if __name__=="__main__":
    unittest.main()
