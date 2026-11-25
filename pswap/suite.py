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
from pswap.i18n import t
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
				return Result(case.name, "FAIL", t("push_swap gives no list of operations to check"), first.ms)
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
	if "Error" in run.stderr or run.stdout.startswith("Error"):
		return result("FAIL", t("Error for valid numbers"))
	operations, wrong = parse_operations(run.stdout)
	if wrong is not None:
		return result("FAIL", t("line {line}: {found} is not an operation", line=wrong[0], found=repr(wrong[1])))
	if case.expects == NO_OPERATION:
		if operations:
			return result("FAIL", t("{operations} on a sorted list: none expected",
				operations=operations_text(len(operations))), ops=len(operations))
		return result("PASS", t("no operation"), ops=0)
	numbers = [int(arg) for arg in case.args]
	end = replay(numbers, operations)
	if not end.sorted:
		return result("FAIL", t("not sorted after {operations}: a = {a}, b = {b}", operations=operations_text(end.count),
			a=_stacks(end.a), b=_stacks(end.b)), ops=end.count)
	if case.expects == BENCH:
		points = scale.points(len(numbers), end.count)
		if not points:
			return result("FAIL", t("{operations}: 0 points (under {limit} for 1)", operations=operations_text(end.count),
				limit=scale.needed(len(numbers), 1)), ops=end.count, points=0)
		return result("PASS", t("{operations}: {points}/5", operations=operations_text(end.count), points=points),
			ops=end.count, points=points)
	if case.limit is not None and end.count > case.limit:
		return result("FAIL", t("{operations}: {limit} at most", operations=operations_text(end.count), limit=case.limit),
			ops=end.count)
	return result("PASS", operations_text(end.count), ops=end.count)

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
		numbers = [int(word) for arg in case.args for word in arg.split()]
	except ValueError:
		return operations_text(len(operations))
	end = replay(numbers, operations)
	return (t("sorts it ({operations})", operations=operations_text(end.count)) if end.sorted
		else t("{operations}, not sorted", operations=operations_text(end.count)))
