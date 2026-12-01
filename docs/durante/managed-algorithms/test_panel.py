from itertools import combinations_with_replacement, product
import unittest

from panel import registered, subset_answer, trail_answer


def exhaust_subsets(weights):
    return {sum(w for w, take in zip(weights, choices) if take)
            for choices in product((False, True), repeat=len(weights))}


def exhaust_trails(edges):
    def walk(v, unused):
        if not unused:
            return True
        for i in unused:
            a, b = edges[i]
            if a == v or b == v:
                if walk(b if a == v else a, unused - {i}):
                    return True
        return False
    return not edges or any(walk(v, set(range(len(edges)))) for edge in edges for v in edge)


class NativePanelTests(unittest.TestCase):
    def test_scalar_subset_oracle_against_enumeration(self):
        queries = range(10)
        for weights in combinations_with_replacement((0, 1, 3, 5, 9), 5):
            reachable = exhaust_subsets(weights)
            expected = "".join("1" if q <= 8 and q in reachable else "0" for q in queries)
            self.assertEqual(subset_answer(8, weights, queries), expected, weights)

    def test_constructed_trail_oracle_against_edge_search(self):
        types = list(combinations_with_replacement(range(3), 2))
        for length in range(5):
            for edges in combinations_with_replacement(types, length):
                self.assertEqual(trail_answer(edges), exhaust_trails(edges), edges)
        self.assertFalse(trail_answer([(0, 1), (0, 1), (2, 3), (2, 3)]))

    def test_all_24_registered_targets_cover_both_outcomes(self):
        manifest, payloads = registered()
        jobs = {(t["problem"], t["scale"], t["language"]) for t in manifest["targets"]}
        self.assertEqual(len(jobs), len(manifest["targets"]))
        self.assertEqual(jobs, set(product(("subset-sum", "euler-trail"), ("short", "medium", "long"),
                                           ("jvm", "beam", "pypy", "js"))))
        for problem, _, _, expected in payloads:
            if problem == "subset-sum":
                self.assertEqual(set(expected.strip()), set(b"01"))
            else:
                self.assertEqual(expected.splitlines(), [b"YES"]*4 + [b"NO"]*3)
