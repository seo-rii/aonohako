"""Verify the normal request and event contract without requiring a privileged local helper."""
import base64
import json
import unittest
from guest import body_for, result_events


class NativeRequestTest(unittest.TestCase):
    def test_all_languages_and_budgets_share_the_worker_contract(self):
        for lang in ("CPP20","PYTHON3","PYPY3"):
            for limit in (1,80,2000):
                row=dict(problem="sample", language=lang, stdin="seed\n", expected_stdout="good\n", limit_ms=limit)
                body=json.loads(body_for(row,b"compiled-or-source"))
                self.assertEqual(set(body),{"lang","problem_id","limits","stdin","expected_stdout","emit_logs","binaries"})
                self.assertEqual(body["lang"],lang)
                self.assertEqual(body["expected_stdout"],"good\n")
                self.assertEqual(body["limits"],dict(time_ms=limit,memory_mb=768,wall_time_ms=5000))
                program,=body["binaries"]
                self.assertEqual((program["name"],program["mode"]),("Main","exec") if lang=="CPP20" else ("Main.py","text"))
                self.assertEqual(base64.b64decode(program["data_b64"],validate=True),b"compiled-or-source")

    def test_wrong_and_incomplete_programs_keep_real_worker_receipt(self):
        for label,output in (("Wrong Answer","wrong\n"),("Time Limit Exceeded","")):
            result={"status":label,"cpu_time_ns":9234000}
            events=[("log",{"stream":"stdout","chunk":output}),("result",result)]
            data="".join(f"event: {name}\ndata: {json.dumps(payload)}\n\n" for name,payload in events).encode()
            self.assertEqual(result_events(data),(result,output))
            with self.assertRaisesRegex(ValueError,"invalid worker event stream"):
                result_events(data+data)
        with self.assertRaises(ValueError):
            result_events(b"event: phase\ndata: {}\n\n")
