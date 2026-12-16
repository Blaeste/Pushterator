"""Running push_swap on the cases, and what Pushterator says of each run.

run_suite gives, in order: ("step", name) when a step starts, ("plan",
count) with the number of results of the step, then a Result for each one.
The runs of a step go in parallel; their results come in the order of the
cases. The step complexity runs nothing: it measures how the operations
of each strategy grow from 100 to 500 numbers.
"""

import math
import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace

from pswap import scale
from pswap.cases import (BENCH, BENCH_MODE, CHECK_KO, CHECK_OK, ERROR, INFO, LEAK, NO_OPERATION, NOTHING, PIPE,
	STEPS, STRATEGIES, build_cases)
from pswap.disorder import disorder, regime
from pswap.i18n import t
from pswap.run import run_program, too_long_text
from pswap.stacks import OPERATIONS, parse_operations, replay

@dataclass
class Result:
	"""A result: PASS, FAIL, CRASH, TIMEOUT, LEAK, MEMERR; WARN (to look at) and INFO are not counted."""
	name: str
	status: str
	detail: str = ""
	ms: int = 0
	ops: int = None
	# The level of a benchmark run: excellent, good, pass, or None.
	level: str = None

	@property
	def suite(self):
		return self.name.split("/", 1)[0]

	@property
	def bad(self):
		return self.status not in ("PASS", "INFO", "WARN")

# valgrind before the program: the leaks and the memory errors make it end with 42.
VALGRIND_OPTIONS = ("--leak-check=full", "--show-leak-kinds=definite,indirect",
	"--errors-for-leak-kinds=definite,indirect", "--error-exitcode=42", "--quiet")
# valgrind is slow: a run under it may take this many times longer.
VALGRIND_SLOWER = 10

# The complexity classes of the subject: their name, and the most the operations may grow from 100 to 500
# numbers, as a power of n (n log n is about n^1.19 there, n√n n^1.5, n² n^2), with some room.
CLASSES = {"n2": ("O(n²)", 2.3), "nsqrtn": ("O(n√n)", 1.75), "nlogn": ("O(n log n)", 1.45)}
CLASS_OF = {"simple": "n2", "medium": "nsqrtn", "complex": "nlogn"}
# The adaptive strategy has the class of the regime of the disorder of its numbers, measured (pswap.disorder).
REGIME_CLASS = {"low": "n2", "medium": "nsqrtn", "high": "nlogn"}
# The runs of 100 then 500 numbers the growth of a strategy is measured on: random ones, but a high disorder for
# the adaptive strategy (random numbers fall on either side of 0.5, where its class changes).
GROWTH_RUNS = {"adaptive": ("high_disorder_100", "high_disorder_500")}
RANDOM_RUNS = ("random_100", "random_500")

def expected_class(strategy, numbers):
	"""The class `strategy` must have on `numbers`: its own, or the one of their disorder for the adaptive one."""
	if strategy == "adaptive":
		return REGIME_CLASS[regime(disorder(numbers))]
	return CLASS_OF[strategy]

def steps_to_run(steps, checker, valgrind):
	"""The steps that will run, in order."""
	return [step for step in STEPS if (steps is None or step in steps) and (step != "leaks" or valgrind)
		and (step != "checker" or checker is not None)
		and (step != "complexity" or steps is None or "strategies" in steps)]

def plan(cases, steps, checker, valgrind):
	"""[(suite, results)] the steps will give, in order."""
	programs = {"push_swap": True, "checker": checker is not None}
	found = []
	for step in steps_to_run(steps, checker, valgrind):
		if step == "complexity":
			found.append(("complexity", len(STRATEGIES)))
			continue
		for case in cases[step]:
			if programs[case.program]:
				suite = case.name.split("/", 1)[0]
				if found and found[-1][0] == suite:
					found[-1] = (suite, found[-1][1] + 1)
				else:
					found.append((suite, 1))
	return found

def planned(cases, steps, checker, valgrind):
	"""How many results the steps will give."""
	return sum(count for _, count in plan(cases, steps, checker, valgrind))

def run_suite(program, checker=None, valgrind=None, seed=42, runs=10, timeout=10, steps=None, workers=None):
	"""Run `program` (push_swap) and `checker` on the cases of `steps` (all of them by default).

	The steps of checker are left out without a checker; the leaks without
	valgrind (its command, like "valgrind").
	"""
	cases = build_cases(seed, runs)
	numbers = {case.name: case.numbers for case in cases["strategies"]}
	programs = {"push_swap": program, "checker": checker}
	workers = workers or min(8, os.cpu_count() or 2)
	strategy_results = []

	def run_case(case):
		target = programs[case.program]
		if case.expects == LEAK:
			run = run_program(target, case.args, stdin=case.stdin, timeout=timeout * VALGRIND_SLOWER,
				prefix=(valgrind, *VALGRIND_OPTIONS), text=True)
			return judge_leak(case, run, timeout * VALGRIND_SLOWER)
		if case.expects == PIPE:
			first = run_program(program, case.args, timeout=timeout, text=True)
			# Too much output is never read.
			operations, wrong = ([], None) if first.too_long else parse_operations(first.stdout)
			if first.failed or first.too_long or first.timed_out or first.signal or wrong is not None:
				return Result(case.name, "FAIL", t("push_swap gives no list of operations to check"), first.ms)
			sorted_ = replay(case.numbers, operations).sorted
			case = replace(case, expects=CHECK_OK if sorted_ else CHECK_KO, stdin=first.stdout)
		return judge(case, run_program(target, case.args, stdin=case.stdin, timeout=timeout, text=True), timeout)

	with ThreadPoolExecutor(max_workers=workers) as pool:
		for step in steps_to_run(steps, checker, valgrind):
			if step == "complexity":
				yield ("step", step)
				yield ("plan", len(STRATEGIES))
				yield from measure_complexity(strategy_results, numbers)
				continue
			todo = [case for case in cases[step] if programs[case.program] is not None]
			if not todo:
				continue
			yield ("step", step)
			yield ("plan", len(todo))
			for result in pool.map(run_case, todo):
				if step == "strategies":
					strategy_results.append(result)
				yield result

def judge_all(program, **options):
	"""The results only, in a list."""
	return [event for event in run_suite(program, **options) if isinstance(event, Result)]

def operations_text(count):
	return t("1 operation") if count == 1 else t("{count} operations", count=count)

def _short(text, length=60):
	text = text.strip()
	return repr(text if len(text) <= length else text[:length] + "…")

def _stacks(numbers, limit=8):
	shown = " ".join(map(str, numbers[:limit]))
	return shown + (f" … ({len(numbers)})" if len(numbers) > limit else "")

def judge(case, run, timeout=10):
	"""The Result of `run` for `case`."""
	result = lambda status, detail="", **more: Result(case.name, status, detail, run.ms, **more)  # noqa: E731
	if run.failed:
		return result("CRASH", t("could not start: {error}", error=run.failed))
	if run.too_long:
		return result("FAIL", too_long_text(run.too_long))
	if run.timed_out:
		return result("TIMEOUT", t("more than {seconds} s", seconds=timeout))
	if run.signal:
		return result("CRASH", run.signal)
	if case.expects == INFO:
		return result("INFO", _describe(case, run))
	if case.expects == ERROR:
		return _judge_error(run, result)
	if case.expects in (CHECK_OK, CHECK_KO):
		return _judge_checker(run, result, "OK" if case.expects == CHECK_OK else "KO")
	if case.expects == NOTHING:
		if run.stdout or run.stderr:
			return result("FAIL", t("something printed with no argument: {output}", output=_short(run.stdout + run.stderr)))
		return result("PASS", t("nothing printed"))
	if run.stderr.strip() == "Error" or run.stdout.startswith("Error"):
		flags = [arg for arg in case.args if arg.startswith("--")]
		if flags:
			return result("FAIL", t("Error with {flags}: does push_swap know them?", flags=" ".join(flags)))
		return result("FAIL", t("Error for valid numbers"))
	if case.expects == BENCH_MODE:
		return judge_bench_mode(case, run, result)
	if run.stderr:
		return result("FAIL", t("something on the standard error without --bench: {output}", output=_short(run.stderr)))
	operations, wrong = parse_operations(run.stdout)
	if wrong is not None:
		return result("FAIL", t("line {line}: {found} is not an operation", line=wrong[0], found=repr(wrong[1])))
	if case.expects == NO_OPERATION:
		if operations:
			return result("FAIL", t("{operations} on a sorted list: none expected",
				operations=operations_text(len(operations))), ops=len(operations))
		return result("PASS", t("no operation"), ops=0)
	numbers = case.numbers
	end = replay(numbers, operations)
	if not end.sorted:
		return result("FAIL", t("not sorted after {operations}: a = {a}, b = {b}", operations=operations_text(end.count),
			a=_stacks(end.a), b=_stacks(end.b)), ops=end.count)
	if case.expects == BENCH:
		level = scale.level(len(numbers), end.count)
		if level is None:
			return result("FAIL", t("{operations}: not validated (under {limit} to pass)",
				operations=operations_text(end.count), limit=scale.needed(len(numbers), "pass")), ops=end.count)
		return result("PASS", t("{operations}: {level}", operations=operations_text(end.count), level=t(level)),
			ops=end.count, level=level)
	return result("PASS", operations_text(end.count), ops=end.count)

# In the report of --bench: the disorder in %, a complexity class, a number after the name of an operation.
PERCENT = re.compile(r"(\d+(?:[.,](\d+))?)\s*%")
CLASS = re.compile(r"O\s*\([^)]*\)")
# The total of the operations, where the subject puts it: after "total" on its line ("total_ops: 7997",
# "Total operations: 7997"), else right after "ops" or "operations"; a whole number, never one of the disorder
# ("49.93%", "Total disorder: 35%").
TOTALS = (re.compile(r"(?i)(?<![a-z])total[^\d\n]{0,30}(\d+)(?!\d)(?![.,]\d)(?![ \t]*%)"),
	re.compile(r"(?i)(?<![a-z])(?:ops|operations)(?![a-z])[^\w\n]{0,4}(\d+)(?!\d)(?![.,]\d)(?![ \t]*%)"))

def find_total(report):
	"""The total of the operations a report of --bench gives, as a str, or None."""
	for pattern in TOTALS:
		found = pattern.search(report)
		if found:
			return found.group(1)
	return None

def classify(text):
	"""The class a text like "O(n log n)" names: n2, nsqrtn, nlogn, or None."""
	text = re.sub(r"[\s*·.]", "", text.lower())
	if "log" in text:
		return "nlogn"
	if any(word in text for word in ("sqrt", "√", "^1,5", "^15", "^(3/2)", "^3/2", "15")):
		return "nsqrtn"
	if any(word in text for word in ("n²", "n^2", "n2", "nn")):
		return "n2"
	return None

def judge_bench_mode(case, run, result):
	"""--bench: the operations still sort, and the standard error gives what the subject asks, right."""
	operations, wrong = parse_operations(run.stdout)
	if wrong is not None:
		return result("FAIL", t("line {line}: {found} is not an operation", line=wrong[0], found=repr(wrong[1])))
	numbers = case.numbers
	if not replay(numbers, operations).sorted:
		return result("FAIL", t("not sorted with --bench"), ops=len(operations))
	report = run.stderr
	problems = []
	measured = disorder(numbers)
	ours = round(measured * 100, 2)
	percent = PERCENT.search(report)
	if percent is None:
		problems.append(t("no disorder in %"))
	elif len(percent.group(2) or "") != 2:
		problems.append(t("the disorder needs two decimals: {found}", found=percent.group(0)))
	elif abs(float(percent.group(1).replace(",", ".")) - ours) > 0.011:
		problems.append(t("disorder {found}, Pushterator finds {ours:.2f}%", found=percent.group(0), ours=ours))
	found_class = CLASS.search(report)
	if found_class is None:
		problems.append(t("no complexity class, like O(n log n)"))
	total = find_total(report)
	if total is None:
		problems.append(t("the total of {count} operations is missing", count=len(operations)))
	elif int(total) != len(operations):
		problems.append(t("total {found} instead of {count}", found=total, count=len(operations)))
	missing, wrong_counts = [], []
	for operation in OPERATIONS:
		# "sa: 3", "[sa] 3", "sa = 3", or "3 sa".
		match = (re.search(rf"(?<![a-z]){operation}(?![a-z])[^\w\n]{{0,4}}(\d+)", report)
			or re.search(rf"(?<!\d)(\d+)[^\w\n]{{0,4}}(?<![a-z]){operation}(?![a-z])", report))
		if match is None:
			missing.append(operation)
		elif int(match.group(1)) != operations.count(operation):
			wrong_counts.append(t("{operation} {found} instead of {count}", operation=operation, found=match.group(1),
				count=operations.count(operation)))
	if missing:
		problems.append(t("no count for {operations}", operations=" ".join(missing)))
	problems += wrong_counts
	if problems:
		return result("FAIL", "; ".join(problems), ops=len(operations))
	summary = t("disorder {disorder:.2f}%, {name}, {operations}: all given", disorder=ours, name=found_class.group(0),
		operations=operations_text(len(operations)))
	if not any(f"--{strategy}" in case.args for strategy in STRATEGIES if strategy != "adaptive"):
		# --adaptive, or no selector: the adaptive strategy is the default of the subject.
		# The regime of the disorder measured, not the one the numbers were made for.
		expected = REGIME_CLASS[regime(measured)]
		said = classify(found_class.group(0))
		if said != expected:
			return result("WARN", t("{summary}, but {expected} is expected for a disorder of {disorder:.2f}%",
				summary=summary, expected=CLASSES[expected][0], disorder=ours), ops=len(operations))
	return result("PASS", summary, ops=len(operations))

def measure_complexity(results, numbers):
	"""For each strategy: how its operations grow from 100 to 500 numbers (GROWTH_RUNS), against its class.

	numbers gives the numbers of each run by its name: the class of the adaptive strategy is the one of their
	disorder, measured. If the 100 and the 500 numbers fall in two regimes, its growth cannot be measured.
	"""
	counts = {result.name: result.ops for result in results if not result.bad and result.ops}
	for strategy in STRATEGIES:
		name = f"complexity/{strategy}"
		runs = [f"strategy_{strategy}/{run}" for run in GROWTH_RUNS.get(strategy, RANDOM_RUNS)]
		small, big = counts.get(runs[0]), counts.get(runs[1])
		if not small or not big:
			yield Result(name, "INFO", t("cannot be measured: a run of 100 or 500 numbers failed"))
			continue
		classes = {expected_class(strategy, numbers[run]) for run in runs}
		if len(classes) > 1:
			yield Result(name, "INFO", t("cannot be measured: the 100 and the 500 numbers fall in two regimes of disorder"))
			continue
		label, most = CLASSES[classes.pop()]
		power = math.log(big / small) / math.log(5)
		growth = t("{small} then {big} operations for 100 then 500 numbers: about n^{power:.2f}", small=small, big=big,
			power=power)
		if strategy == "adaptive":
			growth = t("{growth}, for a disorder of {first:.2f}% then {second:.2f}%", growth=growth,
				first=disorder(numbers[runs[0]]) * 100, second=disorder(numbers[runs[1]]) * 100)
		if power > most:
			yield Result(name, "WARN", t("{growth}, more than {label}", growth=growth, label=label))
		else:
			yield Result(name, "PASS", t("{growth}, within {label}", growth=growth, label=label))

def _judge_checker(run, result, word):
	if run.stdout == f"{word}\n" and not run.stderr:
		return result("PASS", word)
	other = "KO" if word == "OK" else "OK"
	if run.stdout.strip() == other:
		return result("FAIL", t("{expected} expected, the checker says {said}", expected=word, said=other))
	if run.stdout.strip() == word:
		return result("FAIL", t("{word} without its newline", word=word) if not run.stderr
			else t("{word}, but something on the standard error", word=word))
	return result("FAIL", t("{word} expected: standard output {output}, standard error {error}", word=word,
		output=_short(run.stdout), error=_short(run.stderr)))

# What valgrind says: a block lost, or a memory error.
LOST = re.compile(r"([\d,]+) (?:\([^)]*\) )?bytes in ([\d,]+) blocks are (definitely|indirectly) lost")
MEMORY_ERROR = re.compile(r"(Invalid (?:read|write) of size \d+|Invalid free\(\)|Mismatched free\(\)"
	r"|Conditional jump or move depends on uninitialised value\(s\)|Use of uninitialised value[^\n]*)")

# The first frame valgrind gives after an error: "at 0x10A2B3: find_min (utils.c:12)".
WHERE = re.compile(r"at 0x[0-9A-Fa-f]+: ([^\n]+)")

def judge_leak(case, run, timeout):
	"""A run under valgrind: no leak and no memory error."""
	result = lambda status, detail="": Result(case.name, status, detail, run.ms)  # noqa: E731
	if run.failed:
		return result("CRASH", t("could not start: {error}", error=run.failed))
	if run.too_long:
		return result("FAIL", too_long_text(run.too_long))
	if run.timed_out:
		return result("TIMEOUT", t("more than {seconds} s under valgrind", seconds=timeout))
	if run.signal:
		return result("CRASH", run.signal)
	if run.code != 42:
		return result("PASS", t("no leak"))
	error = MEMORY_ERROR.search(run.stderr)
	if error:
		place = WHERE.search(run.stderr, error.end())
		# Without -g, valgrind gives the program instead of the line: its path in the copy says nothing.
		where = re.sub(r" \(in [^)]*\)$", "", place.group(1)) if place else ""
		return result("MEMERR", error.group(1) + (f" · {where}" if where else ""))
	lost = [(int(size.replace(",", "")), int(blocks.replace(",", ""))) for size, blocks, _ in LOST.findall(run.stderr)]
	if lost:
		return result("LEAK", t("{bytes} bytes lost in {blocks} blocks", bytes=sum(s for s, _ in lost),
			blocks=sum(b for _, b in lost)))
	lines = [line.split("== ", 1)[-1] for line in run.stderr.splitlines() if line.startswith("==")]
	return result("MEMERR", " ".join(lines[:2]) or t("valgrind found an error"))

def _judge_error(run, result):
	if run.stderr == "Error\n" and not run.stdout:
		return result("PASS", "Error")
	if run.stdout.strip() == "Error":
		return result("FAIL", t("Error is on the standard output: it goes on the standard error"))
	if run.stderr.strip() == "Error" and not run.stdout:
		return result("FAIL", t("Error without its newline"))
	if "Error" in run.stderr:
		return result("FAIL", t("Error, but also on the standard output: {output}", output=_short(run.stdout)))
	return result("FAIL", t("no Error: standard output {output}, standard error {error}", output=_short(run.stdout),
		error=_short(run.stderr)))

def _describe(case, run):
	"""What push_swap did with an undefined case, in a few words."""
	if run.stderr.strip() == "Error":
		return "Error"
	if not run.stdout and not run.stderr:
		return t("nothing printed")
	operations, wrong = parse_operations(run.stdout)
	if wrong is not None:
		return t("prints {output}", output=_short(run.stdout, 30))
	try:
		# "3 2 1" in one string: its numbers.
		numbers = [int(word) for arg in case.args if not arg.startswith("--") for word in arg.split()]
	except ValueError:
		return operations_text(len(operations))
	end = replay(numbers, operations)
	return (t("sorts it ({operations})", operations=operations_text(end.count)) if end.sorted
		else t("{operations}, not sorted", operations=operations_text(end.count)))
