"""The checker of the bonus: OK, KO, Error, nothing with no argument, and with the push_swap of the student."""

import tempfile
import unittest

from pswap.suite import judge_all
from tests.fakes import make_checker, make_push_swap

class CheckerTestCase(unittest.TestCase):

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.folder = folder.name
		self.push_swap = make_push_swap(self.folder)

	def results(self, mode="good"):
		checker = make_checker(self.folder, mode)
		return {r.name: r for r in judge_all(self.push_swap, checker=checker, seed=3, runs=1, steps=("checker",))}

class TestTheChecker(CheckerTestCase):

	def test_a_good_checker(self):
		results = self.results()
		self.assertTrue(results)
		self.assertEqual({r.status for r in results.values()}, {"PASS"}, {n: r.detail for n, r in results.items()})
		for name in ("checker/ok", "checker/ko_not_sorted", "checker/ko_b_not_empty", "checker/ok_already_sorted",
				"checker/unknown_instruction", "checker/instruction_with_a_space", "checker/not_a_number",
				"checker/duplicate", "checker/no_arguments", "checker/with_push_swap_100"):
			self.assertIn(name, results)

	def test_a_checker_that_always_says_ok(self):
		results = self.results("always_ok")
		self.assertEqual(results["checker/ko_not_sorted"].status, "FAIL")
		self.assertIn("KO expected", results["checker/ko_not_sorted"].detail)

	def test_a_checker_that_accepts_a_wrong_instruction(self):
		results = self.results("accepts_unknown")
		self.assertEqual(results["checker/unknown_instruction"].status, "FAIL")

	def test_no_checker_no_step(self):
		results = judge_all(self.push_swap, seed=3, runs=1, steps=("checker",))
		self.assertEqual(results, [])

if __name__ == "__main__":
	unittest.main()
