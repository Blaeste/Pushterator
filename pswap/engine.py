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

from pswap import __version__, scale
from pswap.cases import BENCH_SIZES, build_cases
from pswap.i18n import language, t
from pswap.names import suite_rows
from pswap.project import Workspace, check_project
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
class Report:
	checks: list = field(default_factory=list)
	results: list = field(default_factory=list)
	bench: dict = field(default_factory=dict)
	# (title, detail) when the tests could not run.
	error: tuple = None
	project: Path = None
	seed: int = 42
	# The copy where push_swap was built, kept for the visualizer (keep=True).
	workspace: object = None
	# The rows of the panel: a row a suite (names.suite_rows).
	suites: list = field(default_factory=list)

	@property
	def conformity_score(self):
		counted = [check for check in self.checks if check.status in ("OK", "KO")]
		return sum(check.status == "OK" for check in counted), len(counted)

	@property
	def test_score(self):
		counted = [result for result in self.results if result.status != "INFO"]
		return sum(not result.bad for result in counted), len(counted)

	@property
	def passed(self):
		return (self.error is None and all(check.status != "KO" for check in self.checks)
			and not any(result.bad for result in self.results))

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

def plan_dict(suites):
	"""The plan event: the number of tests to come, and the rows of the panel."""
	return {"tests": sum(count for _, count in suites), "suites": suite_rows(suites)}

def test_project(source, seed=42, runs=10, timeout=10, valgrind="valgrind", norminette="norminette", steps=None,
		on_event=None, keep=False):
	"""Test the push_swap of the folder `source`."""
	emit = on_event or (lambda kind, data: None)
	source = Path(source).expanduser()
	report = Report(project=source, seed=seed)
	emit("start", {"tester": "pushterator", "version": __version__, "lang": language()})
	if not source.is_dir():
		return _fail(report, emit, t("Folder not found: {path}", path=source), "")
	if valgrind and not shutil.which(valgrind):
		valgrind = None
	workspace = Workspace(source)
	try:
		emit("step", {"step": "subject"})
		project = check_project(workspace, norminette, on_check=lambda check: emit("check", check_dict(check)))
		report.checks = project.checks
		if project.push_swap is None:
			build = next((check for check in project.checks if check.key == "make.build"), None)
			return _fail(report, emit, t("make does not build push_swap: the tests cannot run."),
				build.detail if build else "")
		suites = plan(build_cases(seed, runs), steps, project.checker, valgrind)
		report.suites = suite_rows(suites)
		emit("plan", plan_dict(suites))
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

def _fail(report, emit, title, detail):
	report.error = (title, detail)
	emit("error", {"title": title, "detail": detail})
	return report

def check_dict(check):
	return {"key": check.key, "group": check.group, "label": check.label, "status": check.status,
		"detail": check.detail}

def test_dict(result):
	data = {"name": result.name, "status": result.status, "detail": result.detail, "ms": result.ms}
	if result.ops is not None:
		data["ops"] = result.ops
	if result.level is not None:
		data["level"] = result.level
	return data
