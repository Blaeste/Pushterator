"""Running push_swap on the cases, and what Pushterator says of each run.

run_suite gives, in order: ("step", name) when a step starts, ("plan",
count) with the number of runs of the step, then a Result for each run.
The runs of a step go in parallel; their results come in the order of the
cases.
"""

import os
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace

from pswap import scale
from pswap.cases import (BENCH, CHECK_KO, CHECK_OK, ERROR, INFO, LEAK, NO_OPERATION, NOTHING, PIPE, STEPS,
	build_cases)
from pswap.run import run_program
from pswap.stacks import parse_operations, replay

@dataclass
class Result:
	"""A run judged: PASS, FAIL, CRASH, TIMEOUT, LEAK or INFO (not counted)."""
	name: str
	status: str
	detail: str = ""
	ms: int = 0
	ops: int = None
	points: int = None

	@property
	def suite(self):
		return self.name.split("/", 1)[0]

	@property
	def bad(self):
		return self.status not in ("PASS", "INFO")

# valgrind before the program: the leaks and the memory errors make it end with 42.
VALGRIND_OPTIONS = ("--leak-check=full", "--show-leak-kinds=definite,indirect",
	"--errors-for-leak-kinds=definite,indirect", "--error-exitcode=42", "--quiet")
# valgrind is slow: a run under it may take this many times longer.
VALGRIND_SLOWER = 10

def run_suite(program, checker=None, valgrind=None, seed=42, runs=10, timeout=10, steps=None, workers=None):
	"""Run `program` (push_swap) and `checker` on the cases of `steps` (all of them by default).

	The steps of checker are left out without a checker; the leaks without
	valgrind (its command, like "valgrind").
	"""
	cases = build_cases(seed, runs)
	programs = {"push_swap": program, "checker": checker}
	workers = workers or min(8, os.cpu_count() or 2)

	def run_case(case):
		target = programs[case.program]
		if case.expects == LEAK:
			run = run_program(target, case.args, stdin=case.stdin, timeout=timeout * VALGRIND_SLOWER,
				prefix=(valgrind, *VALGRIND_OPTIONS))
			return judge_leak(case, run, timeout * VALGRIND_SLOWER)
		if case.expects == PIPE:
			first = run_program(program, case.args, timeout=timeout)
			operations, wrong = parse_operations(first.stdout)
			if first.failed or first.timed_out or first.signal or wrong is not None:
				return Result(case.name, "FAIL", "push_swap gives no list of operations to check", first.ms)
			sorted_ = replay([int(arg) for arg in case.args], operations).sorted
			case = replace(case, expects=CHECK_OK if sorted_ else CHECK_KO, stdin=first.stdout)
		return judge(case, run_program(target, case.args, stdin=case.stdin, timeout=timeout), timeout)

	with ThreadPoolExecutor(max_workers=workers) as pool:
		for step in STEPS:
			if (steps is not None and step not in steps) or (step == "leaks" and not valgrind):
				continue
			todo = [case for case in cases[step] if programs[case.program] is not None]
			if not todo:
				continue
			yield ("step", step)
			yield ("plan", len(todo))
			yield from pool.map(run_case, todo)

def judge_all(program, **options):
	"""The results only, in a list."""
	return [event for event in run_suite(program, **options) if isinstance(event, Result)]

def operations_text(count):
	return "1 operation" if count == 1 else f"{count} operations"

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
		return result("CRASH", f"could not start: {run.failed}")
	if run.timed_out:
		return result("TIMEOUT", f"more than {timeout} s")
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
			return result("FAIL", f"something printed with no argument: {_short(run.stdout + run.stderr)}")
		return result("PASS", "nothing printed")
	if "Error" in run.stderr or run.stdout.startswith("Error"):
		return result("FAIL", "Error for valid numbers")
	operations, wrong = parse_operations(run.stdout)
	if wrong is not None:
		return result("FAIL", f"line {wrong[0]}: {wrong[1]!r} is not an operation")
	if case.expects == NO_OPERATION:
		if operations:
			return result("FAIL", f"{len(operations)} operations on a sorted list: none expected", ops=len(operations))
		return result("PASS", "no operation", ops=0)
	numbers = [int(arg) for arg in case.args]
	end = replay(numbers, operations)
	if not end.sorted:
		return result("FAIL", f"not sorted after {end.count} operations: a = {_stacks(end.a)}, b = {_stacks(end.b)}",
			ops=end.count)
	if case.expects == BENCH:
		points = scale.points(len(numbers), end.count)
		if not points:
			return result("FAIL", f"{end.count} operations: 0 points (under {scale.needed(len(numbers), 1)} for 1)",
				ops=end.count, points=0)
		return result("PASS", f"{operations_text(end.count)}: {points}/5", ops=end.count, points=points)
	if case.limit is not None and end.count > case.limit:
		return result("FAIL", f"{operations_text(end.count)}: {case.limit} at most", ops=end.count)
	return result("PASS", operations_text(end.count), ops=end.count)

def _judge_checker(run, result, word):
	if run.stdout == f"{word}\n" and not run.stderr:
		return result("PASS", word)
	other = "KO" if word == "OK" else "OK"
	if run.stdout.strip() == other:
		return result("FAIL", f"{word} expected, the checker says {other}")
	if run.stdout.strip() == word:
		return result("FAIL", f"{word} without its newline" if not run.stderr else f"{word}, but something on the standard error")
	return result("FAIL", f"{word} expected: standard output {_short(run.stdout)}, standard error {_short(run.stderr)}")

# What valgrind says: a block lost, or a memory error.
LOST = re.compile(r"([\d,]+) (?:\([^)]*\) )?bytes in ([\d,]+) blocks are (definitely|indirectly) lost")
MEMORY_ERROR = re.compile(r"(Invalid (?:read|write) of size \d+|Invalid free\(\)|Mismatched free\(\)"
	r"|Conditional jump or move depends on uninitialised value\(s\)|Use of uninitialised value[^\n]*)")

def judge_leak(case, run, timeout):
	"""A run under valgrind: no leak and no memory error."""
	result = lambda status, detail="": Result(case.name, status, detail, run.ms)  # noqa: E731
	if run.failed:
		return result("CRASH", f"could not start: {run.failed}")
	if run.timed_out:
		return result("TIMEOUT", f"more than {timeout} s under valgrind")
	if run.signal:
		return result("CRASH", run.signal)
	if run.code != 42:
		return result("PASS", "no leak")
	error = MEMORY_ERROR.search(run.stderr)
	if error:
		return result("MEMERR", error.group(1))
	lost = [(int(size.replace(",", "")), int(blocks.replace(",", ""))) for size, blocks, _ in LOST.findall(run.stderr)]
	if lost:
		return result("LEAK", f"{sum(s for s, _ in lost)} bytes lost in {sum(b for _, b in lost)} blocks")
	lines = [line.split("== ", 1)[-1] for line in run.stderr.splitlines() if line.startswith("==")]
	return result("MEMERR", " ".join(lines[:2]) or "valgrind found an error")

def _judge_error(run, result):
	if run.stderr == "Error\n" and not run.stdout:
		return result("PASS", "Error")
	if run.stdout.strip() == "Error":
		return result("FAIL", "Error is on the standard output: it goes on the standard error")
	if run.stderr.strip() == "Error" and not run.stdout:
		return result("FAIL", "Error without its newline")
	if "Error" in run.stderr:
		return result("FAIL", f"Error, but also on the standard output: {_short(run.stdout)}")
	return result("FAIL", f"no Error: standard output {_short(run.stdout)}, standard error {_short(run.stderr)}")

def _describe(case, run):
	"""What push_swap did with an undefined case, in a few words."""
	if run.stderr.strip() == "Error":
		return "Error"
	if not run.stdout and not run.stderr:
		return "nothing printed"
	operations, wrong = parse_operations(run.stdout)
	if wrong is not None:
		return f"prints {_short(run.stdout, 30)}"
	try:
		numbers = [int(arg) for arg in case.args]
	except ValueError:
		return f"{len(operations)} operations"
	end = replay(numbers, operations)
	return f"sorts it ({operations_text(end.count)})" if end.sorted else f"{operations_text(end.count)}, not sorted"
