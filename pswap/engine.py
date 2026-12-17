"""The whole run of Pushterator: the project, then the tests, then the benchmarks summed up.

test_project gives a Report. on_event(kind, data), when given, is called
as things happen, with the events of --stream: start, step (subject: the
project; tests), check, plan (the number of runs to come and the rows of
the panel), phase (errors, sorted... : what the tests are doing), test,
error.
"""

import shutil
from dataclasses import dataclass, field
from pathlib import Path

from pswap import NAME, __version__, report as kit, scale
from pswap.cases import BENCH_SIZES, build_cases
from pswap.checks import CopyError, copy_error
from pswap.i18n import language, t
from pswap.names import suite_rows
from pswap.project import Workspace, check_project
# What the tests import from here, from the kit's report.py.
from pswap.report import check_dict, fail, plan_dict, test_dict  # noqa: F401
from pswap.suite import Result, plan, planned, run_suite

@dataclass
class Bench:
	"""The runs of a benchmark: the best, the average and the worst, and the level of the worst (None: not validated)."""
	size: int
	runs: int
	best: int
	average: int
	worst: int
	level: str
	counts: list

@dataclass
class Report(kit.Report):
	"""The Report of the kit, with the benchmarks summed up: {size: Bench}."""
	bench: dict = field(default_factory=dict)

def summarize_bench(results):
	"""{size: Bench} from the results of the benchmarks."""
	bench = {}
	for size in BENCH_SIZES:
		counts = [result.ops for result in results if result.suite == f"bench_{size}" and result.ops is not None]
		if counts:
			bench[size] = Bench(size, len(counts), min(counts), round(sum(counts) / len(counts)), max(counts),
				scale.level(size, max(counts)), counts)
	return bench

def count_runs(checker, valgrind, runs, steps):
	"""How many results the tests will give."""
	return planned(build_cases(runs=runs), steps, checker, valgrind)

def test_project(source, seed=42, runs=10, timeout=10, valgrind="valgrind", norminette="norminette", steps=None,
		on_event=None, keep=False):
	"""Test the push_swap of the folder `source`."""
	emit = on_event or (lambda kind, data: None)
	source = Path(source).expanduser()
	report = Report(project=source, seed=seed)
	emit("start", {"tester": NAME, "version": __version__, "lang": language()})
	if not source.is_dir():
		return fail(report, emit, t("Folder not found: {path}", path=source), "")
	if valgrind and not shutil.which(valgrind):
		valgrind = None
	try:
		workspace = Workspace(source)
	except CopyError as error:
		return fail(report, emit, *copy_error(error.files))
	try:
		emit("step", {"step": "subject"})
		project = check_project(workspace, norminette, on_check=lambda check: emit("check", check_dict(check)))
		report.checks = project.checks
		if project.push_swap is None:
			build = next((check for check in project.checks if check.key == "make.build"), None)
			return fail(report, emit, t("make does not build push_swap: the tests cannot run."),
				build.detail if build else "")
		suites = plan(build_cases(seed, runs), steps, project.checker, valgrind)
		report.suites = suite_rows(suites)
		emit("plan", plan_dict(suites, report.suites))
		emit("step", {"step": "tests"})
		for event in run_suite(project.push_swap, project.checker, valgrind, seed=seed, runs=runs, timeout=timeout,
				steps=steps):
			if isinstance(event, Result):
				report.results.append(event)
				emit("test", test_dict(event))
			elif event[0] == "step":
				emit("phase", {"phase": event[1]})
		report.bench = summarize_bench(report.results)
		return report
	finally:
		if keep:
			report.workspace = workspace
		else:
			workspace.cleanup()
