"""The disorder of the subject: the share of the pairs in the wrong order, and lists made with a given disorder."""

import random
import unittest
from itertools import combinations

from pswap.cases import REGIMES
from pswap.disorder import HIGH_FROM, LOW_UNDER, disorder, regime, with_disorder

def slow_disorder(numbers):
	pairs = list(combinations(numbers, 2))
	return sum(a > b for a, b in pairs) / len(pairs) if pairs else 0.0

class TestDisorder(unittest.TestCase):

	def test_sorted_reversed_and_between(self):
		self.assertEqual(disorder([1, 2, 3, 4]), 0.0)
		self.assertEqual(disorder([4, 3, 2, 1]), 1.0)
		self.assertAlmostEqual(disorder([2, 1, 3]), 1 / 3)
		self.assertEqual(disorder([7]), 0.0)
		self.assertEqual(disorder([]), 0.0)

	def test_the_same_as_counting_every_pair(self):
		rng = random.Random(1)
		for size in (5, 17, 60):
			numbers = rng.sample(range(-1000, 1000), size)
			self.assertAlmostEqual(disorder(numbers), slow_disorder(numbers))

class TestAGivenDisorder(unittest.TestCase):

	def test_close_to_the_target(self):
		rng = random.Random(2)
		for size in (100, 500):
			for target in (0.05, 0.15, 0.35, 0.7, 1.0):
				numbers = with_disorder(rng, size, target)
				self.assertEqual(sorted(numbers), sorted(set(numbers)))
				self.assertEqual(len(numbers), size)
				self.assertAlmostEqual(disorder(numbers), target, delta=0.03, msg=(size, target))

	def test_no_disorder_is_sorted(self):
		numbers = with_disorder(random.Random(3), 50, 0.0)
		self.assertEqual(numbers, sorted(numbers))

class TestTheRegimes(unittest.TestCase):
	"""The thresholds of the subject: low under 0.2, medium from 0.2 to under 0.5, high from 0.5."""

	def test_the_thresholds(self):
		self.assertEqual([regime(value) for value in (0.0, 0.1999, 0.2, 0.4999, 0.5, 1.0)],
			["low", "low", "medium", "medium", "high", "high"])

	def test_each_case_of_a_regime_is_well_inside_it_whatever_the_seed(self):
		"""Never close to a threshold: 0.05 at least from it, for 100 and 500 numbers and the seeds 1 to 200."""
		bounds = {"low": (0.0, LOW_UNDER), "medium": (LOW_UNDER, HIGH_FROM), "high": (HIGH_FROM, 1.0)}
		for name, target in REGIMES:
			low, high = bounds[name]
			for size in (100, 500):
				for seed in range(1, 201):
					value = disorder(with_disorder(random.Random(seed), size, target))
					self.assertEqual(regime(value), name, (name, size, seed, value))
					self.assertGreaterEqual(value - low, 0.05 if low else 0.0, (name, size, seed, value))
					self.assertGreaterEqual(high - value, 0.05, (name, size, seed, value))

if __name__ == "__main__":
	unittest.main()
