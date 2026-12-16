"""The cases of push_swap and what Pushterator says of each run, with the fake programs of tests/fakes.py."""

import tempfile
import time
import unittest
from itertools import permutations
from unittest import mock

from pswap import scale
from pswap.cases import BENCH_MODE, NO_OPERATION, Case, build_cases, naive_operations
from pswap.disorder import disorder, regime
from pswap.run import Run, too_long_text
from pswap.stacks import OPERATIONS
from pswap.suite import Result, find_total, judge, judge_all, judge_leak, measure_complexity, run_suite
from tests.fakes import make_checker, make_push_swap

def by_name(results):
	return {result.name: result for result in results if isinstance(result, Result)}

def bench_report(numbers, operations, name, total="[bench] total_ops: {count}"):
	"""What --bench prints, like the example of the subject; `total` is the line of the total, or None."""
	lines = [f"[bench] disorder: {disorder(numbers) * 100:.2f}%", f"[bench] strategy: Adaptive / {name}"]
	if total is not None:
		lines.append(total.format(count=len(operations)))
	lines.append("[bench] " + "  ".join(f"{operation}: {operations.count(operation)}" for operation in OPERATIONS))
	return "\n".join(lines) + "\n"

def bench_run(numbers, name, made_for=None, report=None):
	"""The Result of a run of --adaptive --bench on `numbers` that sorts them and says the class `name`."""
	operations = naive_operations(numbers)
	case = Case("bench_mode/adaptive", ("--adaptive", "--bench", *map(str, numbers)), BENCH_MODE, regime=made_for)
	run = Run("".join(operation + "\n" for operation in operations),
		report if report is not None else bench_report(numbers, operations, name), 0)
	return judge(case, run)

def near_half(reversed_first):
	"""0 to 99 with the first ones reversed: a disorder of 48.79% for 70 of them, 50.20% for 71."""
	return list(range(reversed_first))[::-1] + list(range(reversed_first, 100))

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

	def test_the_levels_of_100_and_500(self):
		self.assertEqual(scale.level(100, 699), "excellent")
		self.assertEqual(scale.level(100, 700), "good")
		self.assertEqual(scale.level(100, 1499), "good")
		self.assertEqual(scale.level(100, 1999), "pass")
		self.assertIsNone(scale.level(100, 2000))
		self.assertEqual(scale.level(500, 5499), "excellent")
		self.assertEqual(scale.level(500, 7999), "good")
		self.assertEqual(scale.level(500, 11999), "pass")
		self.assertIsNone(scale.level(500, 12000))

	def test_under_how_many(self):
		self.assertEqual((scale.needed(100, "pass"), scale.needed(500, "excellent")), (2000, 5500))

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

	def test_everything_passes(self):
		results = self.results()
		for suite in ("errors", "sorted", "size_2", "size_3", "size_4", "size_5", "random", "strategy_simple",
				"strategy_medium", "strategy_complex", "strategy_adaptive", "complexity", "bench_100", "bench_500",
				"bench_mode"):
			bad = {name: result.detail for name, result in results.items() if name.startswith(suite + "/") and result.bad}
			self.assertEqual(bad, {}, suite)
			self.assertTrue(any(name.startswith(suite + "/") for name in results), suite)
		self.assertEqual(results["errors/no_arguments"].status, "PASS")
		self.assertEqual(results["errors/selector_then_duplicate"].status, "PASS")

	def test_the_number_of_operations_is_given(self):
		results = self.results()
		self.assertLessEqual(results["size_3/3_2_1"].ops, 3)
		self.assertIn("operations", results["size_3/3_2_1"].detail)

	def test_the_level_of_each_benchmark_run(self):
		results = self.results(runs=1, steps=("bench",))
		self.assertEqual((results["bench_100/run_1"].status, results["bench_100/run_1"].level), ("PASS", "good"))
		self.assertIn("good", results["bench_500/run_1"].detail)

	def test_a_selection_sort_does_not_validate_500(self):
		bench = self.results("simple_only", runs=1, steps=("bench",))["bench_500/run_1"]
		self.assertEqual((bench.status, bench.level), ("FAIL", None))
		self.assertIn("under 12000 to pass", bench.detail)

	def test_no_limit_for_a_few_numbers(self):
		"""The subject of 2026 has none: its own example sorts 5 numbers in 13 operations."""
		results = self.results("simple_only", steps=("small",))
		self.assertEqual(self.statuses(results, "size_5"), {"PASS"})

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

	@mock.patch("pswap.run.MAX_OUTPUT", 1 << 16)
	def test_too_much_output_fails_long_before_the_timeout(self):
		start = time.monotonic()
		results = self.results("flood", timeout=10, steps=("sorted",))
		self.assertLess(time.monotonic() - start, 5)
		self.assertEqual(self.statuses(results, "sorted"), {"FAIL"})
		self.assertEqual({result.detail for result in results.values()}, {too_long_text(1 << 16)})

	@mock.patch("pswap.run.MAX_OUTPUT", 1 << 16)
	def test_too_much_output_gives_the_checker_nothing_to_check(self):
		program = make_push_swap(self.folder, "flood")
		checker = make_checker(self.folder)
		results = by_name(run_suite(program, checker=checker, seed=7, runs=2, timeout=10, steps=("checker",)))
		self.assertEqual(results["checker/with_push_swap_100"].status, "FAIL")

	def test_too_much_output_is_never_judged(self):
		case = Case("sorted/one_number", ("42",), NO_OPERATION)
		result = judge(case, Run("", "", too_long=1 << 16))
		self.assertEqual((result.status, result.detail), ("FAIL", too_long_text(1 << 16)))
		result = judge_leak(case, Run("", "", too_long=1 << 16), 100)
		self.assertEqual((result.status, result.detail), ("FAIL", too_long_text(1 << 16)))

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

class TestTheSubjectOf2026(FakeTestCase):
	"""The selectors, the complexity of each strategy, and --bench."""

	def test_each_selector_sorts_every_kind_of_input(self):
		results = self.results(steps=("strategies",))
		for strategy in ("simple", "medium", "complex", "adaptive"):
			self.assertIn(f"strategy_{strategy}/random_500", results)
			self.assertIn(f"strategy_{strategy}/high_disorder_500", results)
			self.assertEqual(self.statuses(results, f"strategy_{strategy}"), {"PASS"})

	def test_the_growth_of_each_strategy(self):
		results = self.results(steps=("strategies", "complexity"))
		self.assertIn("within O(n log n)", results["complexity/complex"].detail)
		self.assertIn("within O(n²)", results["complexity/simple"].detail)
		# The adaptive strategy, on a high disorder: O(n log n).
		self.assertEqual(results["complexity/adaptive"].status, "PASS")
		self.assertIn("for a disorder of 7", results["complexity/adaptive"].detail)
		self.assertIn("within O(n log n)", results["complexity/adaptive"].detail)

	def test_a_medium_strategy_in_n2_is_a_warning(self):
		results = self.results("slow_medium", steps=("strategies", "complexity"))
		self.assertEqual(results["complexity/medium"].status, "WARN")
		self.assertIn("more than O(n√n)", results["complexity/medium"].detail)
		# A warning is not a failure.
		self.assertFalse(results["complexity/medium"].bad)

	def test_bench_gives_everything_right(self):
		results = self.results(steps=("bench_mode",))
		self.assertEqual(results["bench_mode/random_100"].status, "PASS")
		self.assertIn("O(n log n)", results["bench_mode/random_100"].detail)
		self.assertEqual(results["bench_mode/sorted"].status, "PASS")

	def test_bench_ignored(self):
		results = self.results("no_bench", steps=("bench_mode",))
		self.assertEqual(results["bench_mode/random_100"].status, "FAIL")
		self.assertIn("no disorder", results["bench_mode/random_100"].detail)

	def test_a_wrong_total_in_bench(self):
		results = self.results("bench_wrong_count", steps=("bench_mode",))
		self.assertEqual(results["bench_mode/random_100"].status, "FAIL")
		self.assertIn("total", results["bench_mode/random_100"].detail)

	def test_the_class_of_each_regime_of_the_adaptive_strategy(self):
		results = self.results(steps=("bench_mode",))
		# The fake one sorts a medium disorder like a high one: O(n log n) where O(n√n) is expected.
		self.assertEqual(results["bench_mode/adaptive_low"].status, "PASS")
		self.assertEqual(results["bench_mode/adaptive_medium"].status, "WARN")
		self.assertIn("O(n√n) is expected", results["bench_mode/adaptive_medium"].detail)
		self.assertEqual(results["bench_mode/adaptive_high"].status, "PASS")

	def test_nothing_on_the_standard_error_without_bench(self):
		results = self.results("stderr_always", steps=("sorted",))
		self.assertEqual(results["sorted/one_number"].status, "FAIL")
		self.assertIn("without --bench", results["sorted/one_number"].detail)

class TestTheTotalInBench(unittest.TestCase):
	"""The total of the operations, where the subject puts it: total_ops: 7997."""

	def test_the_total_of_the_subject_and_other_names_of_it(self):
		numbers = near_half(80)
		for line in ("[bench] total_ops: {count}", "[bench] Total operations = {count}", "[bench] total: {count}",
				"[bench] operations: {count}", "[bench] ops {count}"):
			report = bench_report(numbers, naive_operations(numbers), "O(n log n)", total=line)
			self.assertEqual(bench_run(numbers, "", report=report).status, "PASS", line)

	def test_no_total(self):
		numbers = near_half(80)
		result = bench_run(numbers, "", report=bench_report(numbers, naive_operations(numbers), "O(n log n)", total=None))
		self.assertEqual(result.status, "FAIL")
		self.assertIn("the total of", result.detail)

	def test_no_total_of_no_operation(self):
		"""0 operations: the 0 of 0.00% or of sa: 0 is no total."""
		# No selector: the adaptive strategy, O(n²) for a disorder of 0.
		case = Case("bench_mode/sorted", ("--bench", "1", "2", "3", "4"), BENCH_MODE)
		result = judge(case, Run("", bench_report([1, 2, 3, 4], [], "O(n²)", total=None), 0))
		self.assertEqual(result.status, "FAIL")
		self.assertIn("the total of 0 operations is missing", result.detail)
		result = judge(case, Run("", bench_report([1, 2, 3, 4], [], "O(n²)"), 0))
		self.assertEqual(result.status, "PASS")

	def test_a_wrong_total(self):
		numbers = near_half(80)
		operations = naive_operations(numbers)
		report = bench_report(numbers, operations, "O(n log n)", total=f"[bench] total_ops: {len(operations) + 1}")
		result = bench_run(numbers, "", report=report)
		self.assertEqual(result.status, "FAIL")
		self.assertIn(f"total {len(operations) + 1} instead of {len(operations)}", result.detail)

	def test_a_number_of_the_disorder_is_no_total(self):
		numbers = near_half(80)
		report = bench_report(numbers, naive_operations(numbers), "O(n log n)", total="[bench] total disorder: 49.93%")
		self.assertIn("the total of", bench_run(numbers, "", report=report).detail)

	def test_a_whole_percent_is_no_total(self):
		"""Total disorder: 35% is no total, and the real total after it is still found."""
		numbers = near_half(80)
		report = bench_report(numbers, naive_operations(numbers), "O(n log n)", total="[bench] Total disorder: 35%")
		self.assertIn("the total of", bench_run(numbers, "", report=report).detail)
		self.assertIsNone(find_total("Total disorder: 35 %\n"))
		self.assertIsNone(find_total("operations: 35%\n"))
		self.assertEqual(find_total("Total disorder: 35%\ntotal_ops: 7997\n"), "7997")
		self.assertEqual(find_total("Total disorder: 35%\nops 7997\n"), "7997")

class TestTheDisorderMeasured(unittest.TestCase):
	"""The class expected of the adaptive strategy comes from the disorder of its numbers, measured."""

	def test_just_under_the_threshold_is_a_medium_disorder(self):
		numbers = near_half(70)
		self.assertEqual(round(disorder(numbers), 4), 0.4879)
		# Made for a high disorder, but under 0.5: O(n√n), like the example of the subject at 49.93%.
		self.assertEqual(bench_run(numbers, "O(n√n)", made_for="high").status, "PASS")
		warned = bench_run(numbers, "O(n log n)", made_for="high")
		self.assertEqual(warned.status, "WARN")
		self.assertIn("O(n√n) is expected for a disorder of 48.79%", warned.detail)

	def test_just_over_the_threshold_is_a_high_disorder(self):
		numbers = near_half(71)
		self.assertEqual(round(disorder(numbers), 4), 0.502)
		self.assertEqual(bench_run(numbers, "O(n log n)", made_for="medium").status, "PASS")
		self.assertIn("O(n log n) is expected", bench_run(numbers, "O(n√n)", made_for="medium").detail)

	def test_no_selector_is_the_adaptive_strategy(self):
		"""--bench alone runs the adaptive strategy, the default: its class is checked as with --adaptive."""
		numbers = near_half(70)
		operations = naive_operations(numbers)

		def run(name):
			return Run("".join(operation + "\n" for operation in operations), bench_report(numbers, operations, name), 0)

		for selector in ((), ("--adaptive",)):
			case = Case("bench_mode/random_100", (*selector, "--bench", *map(str, numbers)), BENCH_MODE)
			self.assertEqual(judge(case, run("O(n√n)")).status, "PASS", selector)
			warned = judge(case, run("O(n log n)"))
			self.assertEqual(warned.status, "WARN", selector)
			self.assertIn("O(n√n) is expected for a disorder of 48.79%", warned.detail)
		# Another selector: its own strategy, not the adaptive one.
		case = Case("bench_mode/with_a_selector", ("--complex", "--bench", *map(str, numbers)), BENCH_MODE)
		self.assertEqual(judge(case, run("O(n log n)")).status, "PASS")

	def test_the_numbers_of_a_regime_are_measured_in_it(self):
		for seed in range(1, 31):
			cases = build_cases(seed, runs=1)
			for case in cases["bench_mode"] + cases["strategies"]:
				made_for = case.regime or (case.name.split("/")[1].split("_")[0] if "_disorder_" in case.name else None)
				if made_for:
					self.assertEqual(regime(disorder(case.numbers)), made_for, (seed, case.name))

	def test_the_growth_of_the_adaptive_strategy(self):
		results = [Result("strategy_adaptive/high_disorder_100", "PASS", ops=600),
			Result("strategy_adaptive/high_disorder_500", "PASS", ops=4000)]
		numbers = {"strategy_adaptive/high_disorder_100": list(range(100, 0, -1)),
			"strategy_adaptive/high_disorder_500": list(range(500, 0, -1))}
		adaptive = by_name(measure_complexity(results, numbers))["complexity/adaptive"]
		self.assertEqual(adaptive.status, "PASS")
		self.assertIn("for a disorder of 100.00% then 100.00%, within O(n log n)", adaptive.detail)
		# The 500 numbers in another regime: no class to measure the growth against.
		numbers["strategy_adaptive/high_disorder_500"] = list(range(500))
		adaptive = by_name(measure_complexity(results, numbers))["complexity/adaptive"]
		self.assertEqual(adaptive.status, "INFO")
		self.assertIn("two regimes", adaptive.detail)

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
