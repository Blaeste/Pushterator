"""./pushterator [folder] [options]: the command line.

In a terminal, Pushterator opens full screen; --plain (or a pipe) prints
the report line by line instead. --json writes the results for other
tools, --stream prints each event as it comes (both for 42pal). The exit
code is 0 when everything passes, 1 when something fails, 2 for a wrong
use.
"""

import argparse
import json
import os
import sys
from pathlib import Path

from pswap import __version__, i18n
from pswap.cases import STEPS

# Where 42pal keeps its settings: Pushterator speaks the language chosen there.
PAL42_SETTINGS = Path.home() / ".42pal" / "settings.json"

def parse_args(argv):
	parser = argparse.ArgumentParser(prog="pushterator", description="A tester of push_swap, with the interface of 42pal.")
	parser.add_argument("folder", nargs="?", help="the folder of the push_swap project (asked when not given)")
	parser.add_argument("--version", action="version", version=f"pushterator {__version__}")
	parser.add_argument("--plain", action="store_true", help="the report line by line, instead of the full screen")
	parser.add_argument("--no-color", action="store_true", help="no colors")
	parser.add_argument("--json", metavar="FILE", help="write the results in JSON")
	parser.add_argument("--stream", action="store_true", help="each event on a line of JSON, as it comes")
	parser.add_argument("--lang", choices=sorted(i18n.languages()), help="the language (default: the one of 42pal, else English)")
	parser.add_argument("--seed", type=int, default=42, help="the seed of the random numbers (default: 42)")
	parser.add_argument("--runs", type=int, default=10, help="runs of each benchmark (default: 10)")
	parser.add_argument("--timeout", type=float, default=10, help="seconds a run may take (default: 10)")
	parser.add_argument("--no-valgrind", action="store_true", help="no leak check")
	parser.add_argument("--no-norm", action="store_true", help="no norminette")
	parser.add_argument("--only", metavar="STEPS", help="only these steps, comma separated: " + ",".join(STEPS))
	parser.add_argument("--visualize", action="store_true", help="build push_swap and open the visualizer at once")
	parser.add_argument("--size", type=int, default=100, help="the numbers of the visualizer at first (default: 100)")
	args = parser.parse_args(argv)
	if args.runs < 1 or args.timeout <= 0 or args.size < 1:
		parser.error("--runs, --timeout and --size must be positive")
	if args.only:
		args.only = tuple(step.strip() for step in args.only.split(",") if step.strip())
		unknown = [step for step in args.only if step not in STEPS]
		if unknown:
			parser.error(f"unknown step: {', '.join(unknown)}")
	return args

def choose_language(args, settings=PAL42_SETTINGS, environ=None):
	"""--lang, else PAL42_LANG, else the language of 42pal, else English."""
	environ = os.environ if environ is None else environ
	code = args.lang or environ.get("PAL42_LANG")
	if not code:
		try:
			code = json.loads(Path(settings).read_text(encoding="utf-8")).get("language")
		except (OSError, ValueError, AttributeError):
			code = None
	return i18n.set_language(code or i18n.DEFAULT)

def options(args):
	"""What test_project needs, from the command line."""
	return dict(seed=args.seed, runs=args.runs, timeout=args.timeout,
		valgrind=None if args.no_valgrind else "valgrind", norminette="" if args.no_norm else "norminette",
		steps=args.only)

def main(argv=None):
	args = parse_args(sys.argv[1:] if argv is None else argv)
	choose_language(args)
	import pswap.cli  # noqa: F401  (puts vendor/ in Python's path)
	if args.visualize:
		from pswap.cli.visualizer import run_visualizer
		return run_visualizer(args)
	headless = args.plain or args.json or args.stream or not sys.stdout.isatty()
	if not headless:
		from pswap.cli.tui import run_app
		return run_app(args)
	return run_plain(args)

def run_plain(args):
	"""The report line by line (or the events, with --stream); return the exit code."""
	from rich.console import Console

	from pswap.cli.display import Progress, report_lines
	from pswap.engine import test_project
	from pswap.i18n import t
	from pswap.report import Stream, to_json

	console = Console(no_color=args.no_color, highlight=False)
	errors = Console(stderr=True, no_color=args.no_color, highlight=False)
	folder = Path(args.folder).expanduser() if args.folder else Path.cwd()
	if not folder.is_dir():
		message = t("Folder not found: {path}", path=folder)
		errors.print(message, markup=False)
		if args.json:
			Path(args.json).write_text(json.dumps({"format": 1, "tester": "pushterator", "version": __version__,
				"lang": i18n.language(), "error": {"title": message, "detail": ""}, "notes": [], "conformity": [],
				"tests": [], "bench": {}}), encoding="utf-8")
		return 2
	if args.stream:
		report = test_project(folder.resolve(), on_event=Stream(sys.stdout), **options(args))
	else:
		progress = Progress()
		with console.status(progress.text(), spinner="dots") as spinner:
			def on_event(kind, data):
				progress.update(kind, data)
				spinner.update(progress.text())
			report = test_project(folder.resolve(), on_event=on_event, **options(args))
		for line in report_lines(report):
			console.print(line)
	if args.json:
		to_json(report, args.json, lang=i18n.language())
	return 0 if report.passed else 1
