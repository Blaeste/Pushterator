"""What the kit needs to know about Pushterator: the project it tests, its texts, its steps, its options, its tool.

The kit is the set of files that are the same in Pushterator, Linerator and
Printerator: each one says so on its first line. Whatever differs between
the testers, they read here, in the tester's own tester.py. The contract,
so that nothing imports in a circle:
- like the rest of the core, the standard library only;
- at its top, this module imports only i18n, and modules of the tester that
  import no kit module other than i18n (here: cases, names, scale); anything
  else is imported inside the function that needs it;
- a kit module imports it at its top (`from . import tester`, or
  `from .. import tester` in cli/) and reads `tester.X` when it runs;
- the kit may also import the tester's names (suite_name, suite_rows) and
  engine (test_project): every tester has them, with that API.
"""

from . import cases
from .i18n import N_, t

# The project of the subject, as the student names it.
PROJECT = "push_swap"
# The line under the usage of --help.
DESCRIPTION = "A tester of push_swap (subject of 2026)."

# What make builds at the root of the project: never copied, so that make starts from nothing (checks.Workspace).
BUILT = ("push_swap", "checker")
# The file names that make a folder worth asking looks_like_project (find.iter_projects).
MARKERS = ("Makefile", "makefile")

def looks_like_project(folder):
	"""True when `folder` has a Makefile that speaks of push_swap."""
	from .find import makefile_mentions
	return makefile_mentions(folder, "push_swap")

def notes(report):
	"""What the report says besides the tests, in the JSON and at the end of the report: nothing here.

	The benchmarks are in "bench" and drawn from "suites": the notes would say them twice.
	"""
	return []

def json_extra(report):
	"""What the JSON adds after "tests": the benchmarks ("bench"; empty when nothing ran, report None)."""
	bench = report.bench if report is not None else {}
	return {"bench": {str(size): {"runs": run.runs, "best": run.best, "average": run.average, "worst": run.worst,
		"level": run.level, "counts": run.counts} for size, run in bench.items()}}

# The steps of --only, in their order.
STEPS = cases.STEPS

# What the tests are doing, in the counter (the phase events of engine.test_project).
PHASES = {
	"errors": N_("errors"),
	"sorted": N_("already sorted"),
	"small": N_("small lists"),
	"random": N_("random sizes"),
	"strategies": N_("strategies"),
	"complexity": N_("complexity"),
	"bench": N_("benchmarks"),
	"bench_mode": "--bench",
	"checker": N_("checker (bonus)"),
	"leaks": N_("leaks (valgrind)"),
	"info": N_("undefined cases"),
}
# The suites of the benchmarks, drawn as bars (bench_mode is the report of --bench, another suite).
BENCHMARKS = ("bench_100", "bench_500")

# The home screen of the full screen: under the logo, above the folder, and what the list of folders says.
TAGLINE = N_("push_swap tester")
FOLDER_LABEL = N_("Folder of your push_swap")
LOOKING = N_("Looking for your push_swap… {count} found")
NOT_FOUND = N_("No push_swap found: type its path, or browse from ~/.")
IS_PROJECT = N_("✓ a push_swap project: Enter tests it")

def add_run_arguments(parser):
	"""The options of the run, after --lang in --help."""
	parser.add_argument("--seed", type=int, default=42, help="the seed of the random numbers (default: 42)")
	parser.add_argument("--runs", type=int, default=10, help="runs of each benchmark (default: 10)")
	parser.add_argument("--timeout", type=float, default=10, help="seconds a run may take (default: 10)")
	parser.add_argument("--no-valgrind", action="store_true", help="no leak check")

def add_tool_arguments(parser):
	"""--visualize, which every tester has (it opens the tool at once, run_tool), and the options of the tool: last."""
	parser.add_argument("--visualize", action="store_true", help="build push_swap and open the visualizer at once")
	parser.add_argument("--size", type=int, default=100, help="the numbers of the visualizer at first (default: 100)")

def check_arguments(parser, args):
	"""What argparse cannot check: parser.error says it, with the code 2."""
	if args.runs < 1 or args.timeout <= 0 or args.size < 1:
		parser.error("--runs, --timeout and --size must be positive")

def options(args):
	"""What engine.test_project needs, from the command line."""
	return dict(seed=args.seed, runs=args.runs, timeout=args.timeout,
		valgrind=None if args.no_valgrind else "valgrind", norminette="" if args.no_norm else "norminette",
		steps=args.only)

def run_tool(args):
	"""--visualize: build push_swap and open the visualizer at once; return the exit code."""
	from .cli.visualizer import run_visualizer
	return run_visualizer(args)

# The tool the v key opens on a report: its hint at the bottom of the run screen, its binding, its look (in cli/).
TOOL_HINT = N_("visualize")
TOOL_BINDING = "Visualizer"
TOOL_CSS = "visualizer.tcss"

def tool_options(args):
	"""What the tool needs from the command line, given to the full screen (TesterApp(**options)): nothing here."""
	return {}

def open_tool(app, report):
	"""v on a report: the visualizer on the worst run of the benchmark of 100, with the push_swap built (or 100 numbers)."""
	import random

	from .cases import build_cases
	from .cli.visualizer import VisualizerScreen
	workspace = getattr(report, "workspace", None)
	program = workspace.program("push_swap") if workspace is not None else None
	if program is None:
		app.notify(t("The visualizer needs push_swap built: run the tests first."), severity="warning")
		return
	runs = [result for result in report.results if result.suite == "bench_100" and result.ops is not None]
	if runs:
		worst = max(runs, key=lambda result: result.ops)
		cases = build_cases(report.seed, app.options.get("runs", 10))["bench"]
		numbers = [int(arg) for arg in next(case.args for case in cases if case.name == worst.name)]
	else:
		numbers = random.Random(report.seed).sample(range(-10000, 10000), 100)
	app.push_screen(VisualizerScreen(program, numbers))
