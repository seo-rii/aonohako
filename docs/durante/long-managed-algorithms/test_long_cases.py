import json
from collections import Counter
import unittest

from long_cases import HERE, euler_input, subset_input
from measure import summarize


class LongPanelTests(unittest.TestCase):
    def test_lattice_oracle_against_all_subsets(self):
        for seed in range(5):
            data, answer = subset_input(8, 7, 96, seed)
            fields = data.decode().split()
            cap, n, count = map(int, fields[1:4])
            weights = list(map(int, fields[4:4 + n]))
            queries = list(map(int, fields[4 + n:]))
            self.assertEqual(len(queries), count)
            self.assertEqual(sum(w for w in weights if w <= cap), cap)
            reachable = {0}
            for weight in weights:
                reachable |= {v + weight for v in reachable}
            expected = "".join("1" if q <= cap and q in reachable else "0" for q in queries)
            self.assertEqual(answer, (expected + "\n").encode())
            self.assertEqual(set(expected), {"0", "1"})

    def test_shuffled_graph_answers_match_independent_connectivity(self):
        data, answer = euler_input(5, 5, 14, 1234)
        tokens = iter(data.decode().split())
        self.assertEqual(next(tokens), "euler")
        count = int(next(tokens))
        result = []
        for _ in range(count):
            vertices, edges = int(next(tokens)), int(next(tokens))
            degree = Counter()
            # Explicitly union component sets, independent of the trail-construction oracle.
            groups = [{v} for v in range(vertices)]
            for _ in range(edges):
                u, v = int(next(tokens)), int(next(tokens))
                degree[u] += 1
                degree[v] += 1
                left = next(s for s in groups if u in s)
                right = next(s for s in groups if v in s)
                if left is not right:
                    left.update(right)
                    groups.remove(right)
            connected = sum(bool(g.intersection(degree)) for g in groups) <= 1
            result.append("YES" if connected and sum(v % 2 for v in degree.values()) in (0, 2) else "NO")
        self.assertIsNone(next(tokens, None))
        self.assertEqual(answer.decode().splitlines(), result)
        self.assertEqual(count, 35)
        self.assertEqual(set(result), {"YES", "NO"})

    def test_replay_checks_exact_output_and_accounting(self):
        data = json.loads((HERE / "local.json").read_bytes())
        registration = json.loads((HERE / "registration.json").read_bytes())
        self.assertEqual(len(summarize(data, registration)), 8)
        row = data["trials"][0]
        for key, replacement in (("input_sha256", ""), ("stdout_sha256", ""), ("user_ns", -1), ("rep", 7)):
            with self.subTest(field=key):
                original = row[key]
                row[key] = replacement
                with self.assertRaises(ValueError):
                    summarize(data, registration)
                row[key] = original


if __name__ == "__main__":
    unittest.main()
