"""The names of the suites of tests, in the language chosen, and the rows of the panels that draw them.

The panel of the full screen (and the one of 42pal, from the JSON) draws a
row a suite: a cell a test for the tests, a bar a run for the benchmarks
(as high as its operations, in the color of its level).
"""

from pswap import scale
from pswap.i18n import N_, t

# The name of each suite of tests (bench_<size> apart).
SUITES = {
	"errors": N_("errors"),
	"sorted": N_("already sorted"),
	"size_2": N_("2 numbers"),
	"size_3": N_("3 numbers"),
	"size_4": N_("4 numbers"),
	"size_5": N_("5 numbers"),
	"random": N_("random sizes"),
	"strategy_simple": "--simple",
	"strategy_medium": "--medium",
	"strategy_complex": "--complex",
	"strategy_adaptive": "--adaptive",
	"complexity": N_("complexity of the strategies"),
	"bench_mode": "--bench",
	"checker": N_("checker (bonus)"),
	"leaks": N_("leaks (valgrind)"),
	"info": N_("undefined cases"),
}
# The levels of the benchmarks, to be translated where they are shown.
LEVEL_NAMES = (N_("excellent"), N_("good"), N_("pass"))

def bench_size(suite):
	"""100 for bench_100, else None."""
	if suite.startswith("bench_") and suite[len("bench_"):].isdigit():
		return int(suite[len("bench_"):])
	return None

def suite_name(suite):
	size = bench_size(suite)
	if size is not None:
		return t("{size} numbers", size=size)
	return t(SUITES.get(suite, suite))

def suite_rows(plan):
	"""The rows of the panel from [(suite, tests)]: {key, name, group, label, tests}; the undefined cases apart.

	A row of benchmarks has its levels too (best first: {key, name, under}),
	the unit of its counts and a short name for the verdict. The suites come
	first, the benchmarks last.
	"""
	rows = []
	for key, count in plan:
		if key == "info":
			continue
		size = bench_size(key)
		row = {"key": key, "name": suite_name(key), "group": t("Benchmarks") if size else t("Suites"),
			"label": suite_name(key), "tests": count}
		if size in scale.LEVELS:
			row.update(levels=[{"key": name, "name": t(name), "under": limit} for limit, name in scale.LEVELS[size]],
				unit=t("operations"), short=str(size))
		rows.append(row)
	return sorted(rows, key=lambda row: "levels" in row)
