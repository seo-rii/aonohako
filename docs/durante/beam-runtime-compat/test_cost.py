import copy
import json
import unittest

from replay import HERE, replay_native_cost


class NativeControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.recorded = json.loads((HERE / "native-cost.json").read_bytes())

    def test_checks_all_controls_and_their_ratios(self):
        self.assertEqual(replay_native_cost(self.recorded), 210)

    def test_rejects_missing_replaced_or_relabeled_control(self):
        damaged = [copy.deepcopy(self.recorded) for _ in range(4)]
        damaged[0]["rows"].pop()
        damaged[1]["rows"][0]["stdout_sha256"] = "incorrect"
        damaged[2]["rows"][0] = damaged[2]["rows"][1]
        damaged[3]["cases"]["beam-bfs-long"]["emu_over_jit"] = 0.5
        for data in damaged:
            with self.subTest(), self.assertRaises(ValueError):
                replay_native_cost(data)
