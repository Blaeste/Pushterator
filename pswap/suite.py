"""Running push_swap on the cases, and what Pushterator says of each run.

run_suite gives, in order: ("step", name) when a step starts, ("plan",
count) with the number of runs of the step, then a Result for each run.
The runs of a step go in parallel; their results come in the order of the
cases.
"""

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from pswap import scale
from pswap.cases import BENCH, ERROR, INFO, NO_OPERATION, NOTHING, STEPS, build_cases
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

def run_suite(program, seed=42, runs=10, timeout=10, steps=None, workers=None):
	"""Run `program` on the cases of `steps` (all of them by default)."""
	cases = build_cases(seed, runs)
	workers = workers or min(8, os.cpu_count() or 2)
	with ThreadPoolExecutor(max_workers=workers) as pool:
		for step in STEPS:
			if steps is not None and step not in steps:
				continue
			yield ("step", step)
			yield ("plan", len(cases[step]))
			yield from pool.map(lambda case: judge(case, run_program(program, case.args, timeout=timeout), timeout),
				cases[step])

def judge_all(program, **options):
	"""The results only, in a list."""
	return [event for event in run_suite(program, **options) if isinstance(event, Result)]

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
		return result("PASS", f"{end.count} operations: {points}/5", ops=end.count, points=points)
	if case.limit is not None and end.count > case.limit:
		return result("FAIL", f"{end.count} operations: {case.limit} at most", ops=end.count)
	return result("PASS", f"{end.count} operations", ops=end.count)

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
	return f"sorts it ({end.count} operations)" if end.sorted else f"{end.count} operations, not sorted"
