from fractions import Fraction as F
import unittest

from replacement_bounds import misses_every_sample, probe_distance, scale_bounds


class ReplacementBoundsTests(unittest.TestCase):
    def test_scale_bound_extremes_straddle_the_optimal_multiplier(self):
        low, high = F(3, 4), F(7, 5)
        lower, upper, error = scale_bounds(low, high)
        self.assertGreater(lower, upper)
        multiplier = 2 / (low + high)
        self.assertEqual(1 - multiplier * low, error)
        self.assertEqual(multiplier * high - 1, error)
        self.assertEqual(scale_bounds(F(7, 10), F(13, 10)), (1, 1, F(3, 10)))

    def test_sample_gap_can_miss_even_inside_the_native_range(self):
        self.assertTrue(misses_every_sample(F(100), [50, 200]))
        self.assertFalse(misses_every_sample(F(100), [50, 100, 200]))
        self.assertFalse(misses_every_sample(F(130), [100, 200]))

    def test_symmetric_displacement_includes_the_worst_probe(self):
        old = [F(8), F(3), F(5)]
        new = [F(8), F(4), F(3)]
        self.assertEqual(probe_distance(old, new), F(5, 3))
        self.assertEqual(probe_distance(old, new), probe_distance(new, old))
        with self.assertRaises(ValueError):
            probe_distance(old, new[:2])
