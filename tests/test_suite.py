"""The cases of push_swap and what Pushterator says of each run, with the fake programs of tests/fakes.py."""

import tempfile
import unittest
from itertools import permutations

from pswap import scale
from pswap.cases import build_cases
from pswap.suite import Result, judge_all, run_suite
from tests.fakes import make_push_swap

def by_name(results):
	return {result.name: result for result in results if isinstance(result, Result)}

class FakeTestCase(unittest.TestCase):

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.folder = folder.name

	def results(self, mode="good", runs=2, timeout=5, steps=None):
		program = make_push_swap(self.folder, mode)
		return by_name(run_suite(program, seed=7, runs=runs, timeout=timeout, steps=steps))

	def statuses(self, results, suite):
		return {result.status for name, result in results.items() if name.startswith(suite + "/")}

class TestTheScale(unittest.TestCase):

	def test_the_points_of_100_and_500(self):
		self.assertEqual(scale.points(100, 699), 5)
		self.assertEqual(scale.points(100, 700), 4)
		self.assertEqual(scale.points(100, 1499), 1)
		self.assertEqual(scale.points(100, 1500), 0)
		self.assertEqual(scale.points(500, 5499), 5)
		self.assertEqual(scale.points(500, 11500), 0)

	def test_the_limits_of_few_numbers(self):
		self.assertEqual((scale.LIMITS[3], scale.LIMITS[5]), (3, 12))

class TestTheCases(unittest.TestCase):

	def test_the_same_seed_gives_the_same_numbers(self):
		self.assertEqual(build_cases(seed=1, runs=3), build_cases(seed=1, runs=3))
		self.assertNotEqual(build_cases(seed=1, runs=3), build_cases(seed=2, runs=3))

	def test_every_permutation_of_3_and_5(self):
		cases = build_cases(seed=1, runs=1)
		size_5 = [case for case in cases["small"] if case.name.startswith("size_5/")]
		self.assertEqual(len(size_5), 120)
		self.assertEqual(len({tuple(case.args) for case in size_5}), 120)
		patterns = {case.name.split("/")[1] for case in cases["small"] if case.name.startswith("size_3/")}
		self.assertEqual(patterns, {"_".join(map(str, p)) for p in permutations((1, 2, 3))})

	def test_the_benchmarks(self):
		cases = build_cases(seed=1, runs=4)
		sizes = [len(case.args) for case in cases["bench"]]
		self.assertEqual(sizes, [100] * 4 + [500] * 4)
		self.assertTrue(all(len(set(case.args)) == len(case.args) for case in cases["bench"]))

class TestAGoodProgram(FakeTestCase):

	def test_everything_but_the_benchmarks_passes(self):
		results = self.results()
		for suite in ("errors", "sorted", "size_2", "size_3", "size_4", "size_5", "random"):
			self.assertEqual(self.statuses(results, suite), {"PASS"}, suite)
		self.assertEqual(results["errors/no_arguments"].status, "PASS")

	def test_the_number_of_operations_is_given(self):
		results = self.results()
		self.assertLessEqual(results["size_3/3_2_1"].ops, 3)
		self.assertIn("operations", results["size_3/3_2_1"].detail)

	def test_a_naive_sort_gets_no_point_for_500(self):
		results = self.results(runs=1)
		bench = results["bench_500/run_1"]
		self.assertEqual((bench.status, bench.points), ("FAIL", 0))
		self.assertIn("0 points", bench.detail)
		# For 100 numbers, a selection sort is worth a point at most.
		self.assertLessEqual(results["bench_100/run_1"].points, 1)

	def test_the_undefined_cases_are_shown_not_counted(self):
		results = self.results()
		self.assertEqual(self.statuses(results, "info"), {"INFO"})
		self.assertIn("sorts", results["info/plus_sign"].detail)
		self.assertIn("Error", results["info/empty_string"].detail)
		self.assertIn("sorts", results["info/leading_zeros"].detail)
		self.assertIn("Error", results["info/one_string"].detail)

class TestBrokenPrograms(FakeTestCase):

	def test_error_on_the_standard_output(self):
		results = self.results("error_on_stdout", steps=("errors",))
		self.assertEqual(results["errors/duplicate"].status, "FAIL")
		self.assertIn("standard error", results["errors/duplicate"].detail)

	def test_error_without_its_newline(self):
		results = self.results("no_newline", steps=("errors",))
		self.assertIn("newline", results["errors/not_a_number"].detail)

	def test_no_error_at_all(self):
		results = self.results("accepts_all", steps=("errors",))
		self.assertEqual(results["errors/not_a_number"].status, "FAIL")
		self.assertIn("no Error", results["errors/not_a_number"].detail)

	def test_a_crash(self):
		results = self.results("crash", steps=("sorted",))
		self.assertEqual(self.statuses(results, "sorted"), {"CRASH"})
		self.assertIn("SIGSEGV", results["sorted/one_number"].detail)

	def test_a_timeout(self):
		results = self.results("slow", timeout=0.3, steps=("sorted",))
		self.assertEqual(results["sorted/one_number"].status, "TIMEOUT")

	def test_an_operation_that_does_not_exist(self):
		results = self.results("garbage", steps=("small",))
		self.assertEqual(results["size_3/3_2_1"].status, "FAIL")
		self.assertIn("'swap'", results["size_3/3_2_1"].detail)

	def test_not_sorted_at_the_end(self):
		results = self.results("unsorted", steps=("small",))
		self.assertEqual(results["size_3/3_2_1"].status, "FAIL")
		self.assertIn("not sorted", results["size_3/3_2_1"].detail)

	def test_operations_on_a_sorted_list_and_with_no_argument(self):
		results = self.results("chatty", steps=("sorted", "errors"))
		self.assertEqual(results["sorted/already_sorted"].status, "FAIL")
		self.assertIn("none expected", results["sorted/already_sorted"].detail)
		self.assertEqual(results["errors/no_arguments"].status, "FAIL")

class TestTheEvents(FakeTestCase):

	def test_the_steps_the_plan_then_the_results(self):
		program = make_push_swap(self.folder)
		events = list(run_suite(program, seed=7, runs=1, steps=("errors", "sorted")))
		steps = [event[1] for event in events if isinstance(event, tuple) and event[0] == "step"]
		self.assertEqual(steps, ["errors", "sorted"])
		plan = [event[1] for event in events if isinstance(event, tuple) and event[0] == "plan"]
		results = [event for event in events if isinstance(event, Result)]
		self.assertEqual(sum(plan), len(results))
		self.assertEqual(len(plan), 2)

	def test_judge_all_gives_the_results_only(self):
		program = make_push_swap(self.folder)
		results = judge_all(program, seed=7, runs=1, steps=("errors",))
		self.assertTrue(all(isinstance(result, Result) for result in results))

if __name__ == "__main__":
	unittest.main()
