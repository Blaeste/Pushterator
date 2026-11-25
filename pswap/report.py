"""The results for other tools (42pal): the JSON of --json (format 1, like libfterator) and --stream.

The JSON is written even when nothing could run. Its fields are those of
libfterator, plus the operations and the level of each test, the
benchmarks ("bench"), and "suites": the name of each suite and the rows of
the panel (names.suite_rows), so that 42pal shows them like Pushterator
does, the benchmarks drawn as bars.
"""

import json
from pathlib import Path

from pswap import __version__
from pswap.engine import check_dict, test_dict

JSON_FORMAT = 1

def to_dict(report, lang="en"):
	error = {"title": report.error[0], "detail": report.error[1]} if report.error else None
	return {
		"format": JSON_FORMAT,
		"tester": "pushterator",
		"version": __version__,
		"lang": lang,
		"seed": report.seed,
		"log": None,
		"error": error,
		# The benchmarks are in "bench" and drawn from "suites": the notes would say them twice.
		"notes": [],
		"conformity": [check_dict(check) for check in report.checks],
		"tests": [test_dict(result) for result in report.results],
		"bench": {str(size): {"runs": bench.runs, "best": bench.best, "average": bench.average, "worst": bench.worst,
			"level": bench.level, "counts": bench.counts} for size, bench in report.bench.items()},
		"suites": report.suites,
	}

def to_json(report, path, lang="en"):
	Path(path).write_text(json.dumps(to_dict(report, lang), ensure_ascii=False, indent=1), encoding="utf-8")

class Stream:
	"""--stream: each event on a line of JSON, as it comes."""

	def __init__(self, out):
		self.out = out

	def __call__(self, kind, data):
		self.out.write(json.dumps({"event": kind, **data}, ensure_ascii=False) + "\n")
		self.out.flush()
