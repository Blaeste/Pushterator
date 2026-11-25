"""How Pushterator looks: the report and the progress, as rich Texts, for the terminal and the full screen.

The style is the one of 42pal: green for what passes, red for what fails,
violet for what matters.
"""

from pathlib import Path

from rich.panel import Panel
from rich.text import Text

from pswap import scale
from pswap.i18n import N_, t

# The style of each status; any other one (FAIL, CRASH, LEAK...) is a failure.
STYLES = {"OK": "green", "PASS": "green", "KO": "red", "WARN": "yellow", "SKIP": "dim", "INFO": "cyan"}

# The name of each suite of tests, in the report.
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
}

# What the tests are doing, in the counter.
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

ACCENT = "bold #a5b4fc"

# Said at the bottom of the home screen and at the end of the report.
DISCLAIMER = N_("A helper tool, not an oracle: it does not cover every test of the evaluation. Test your project yourself too.")

def short_path(path):
	"""`path` with ~ for the home folder."""
	path = Path(path)
	home = Path.home()
	if path == home:
		return "~"
	if home in path.parents:
		return "~/" + path.relative_to(home).as_posix()
	return path.as_posix()

def status(word):
	return Text(f"{word:8}", style=STYLES.get(word, "red"))

def leader(name, width=30):
	"""`name` then dots up to `width`."""
	text = Text("  " + name + " ")
	text.append("." * max(2, width - len(name)), style="dim")
	return text

def score(passed, total):
	return Text(f" {passed}/{total}", style="green" if passed == total else "red")

def details(text, indent=12, lines=4):
	return [Text(" " * indent + line, style="dim") for line in text.splitlines()[:lines]]

# The levels of the benchmarks, to be translated where they are shown.
LEVEL_NAMES = (N_("excellent"), N_("good"), N_("pass"))

# The color of each level of the benchmarks, and of not validated (None).
LEVEL_STYLES = {"excellent": "bold green", "good": "bold #a3e635", "pass": "bold yellow", None: "bold red"}

def level_text(level):
	return Text(t(level) if level else t("not validated"), style=LEVEL_STYLES[level])

def level_bar(size, count, width=12):
	"""A bar that fills up to the limit of pass: the fewer operations, the shorter."""
	limit = scale.needed(size, "pass")
	filled = min(width, round(width * count / limit))
	return Text("━" * filled, style=LEVEL_STYLES[scale.level(size, count)]).append("─" * (width - filled), style="dim")

# The suites of the benchmarks (bench_mode is the report of --bench, another suite).
BENCHMARKS = ("bench_100", "bench_500")

def suites(results):
	"""[(suite, [results])] in the order of the results, the benchmarks and the undefined cases apart."""
	grouped = []
	for result in results:
		if result.suite in BENCHMARKS or result.suite == "info":
			continue
		if not grouped or grouped[-1][0] != result.suite:
			grouped.append((result.suite, []))
		grouped[-1][1].append(result)
	return grouped

def check_lines(checks):
	lines, group = [], None
	for check in checks:
		if check.group != group:
			group = check.group
			lines.append(Text("  " + group, style="bold"))
		line = Text("    ")
		line.append_text(status(check.status))
		line.append(check.label)
		lines.append(line)
		if check.status != "OK" and check.detail:
			lines += details(check.detail, indent=14, lines=6)
	return lines

def result_line(result):
	line = Text("    ")
	line.append_text(status(result.status))
	line.append(result.name.split("/", 1)[-1])
	return [line] + details(result.detail, lines=3)

def bench_lines(report):
	"""Each benchmark: its level and its numbers, then a bar and the next level to reach."""
	lines = []
	for size, bench in report.bench.items():
		line = Text(f"  {t('{size} numbers', size=size):14}")
		level = level_text(bench.level)
		line.append_text(level)
		line.append(" " * max(1, 11 - len(level.plain)))
		line.append(t("best {best} · average {average} · worst {worst}", best=bench.best, average=bench.average,
			worst=bench.worst))
		lines.append(line)
		target = Text(" " * 16)
		target.append_text(level_bar(size, bench.worst))
		better = scale.ORDER[:scale.ORDER.index(bench.level)] if bench.level else scale.ORDER
		if better:
			target.append(" " + t("{level} under {count} operations", level=t(better[-1]),
				count=scale.needed(size, better[-1])), style="dim")
		lines.append(target)
	for result in report.results:
		if result.suite in BENCHMARKS and result.bad and result.ops is None:
			lines += result_line(result)
	return lines

def suite_lines(suite, results):
	"""A suite: its score, then its failures and its warnings; one line when they all fail the same way."""
	counted = [result for result in results if result.status != "INFO"]
	bad = [result for result in counted if result.bad]
	line = leader(t(SUITES.get(suite, suite)))
	if not counted:
		line.append(" " + t("not measured"), style="dim")
		return [line] + details(results[0].detail, indent=4, lines=1)
	line.append_text(score(len(counted) - len(bad), len(counted)))
	lines = [line]
	if len(bad) > 2 and len(bad) == len(counted) and len({result.detail for result in bad}) == 1:
		same = Text("    ")
		same.append_text(status(bad[0].status))
		same.append(t("all {count}", count=len(bad)))
		return lines + [same] + details(bad[0].detail, lines=2)
	# The failures, then the warnings (not counted, but to look at).
	shown = bad + [result for result in results if result.status == "WARN"]
	for result in shown[:10]:
		lines += result_line(result)
	if len(shown) > 10:
		lines.append(Text("    " + t("… and {count} more", count=len(shown) - 10), style="dim"))
	return lines

def report_lines(report, name="pushterator"):
	"""The whole report: the project, the tests by suite, the benchmarks, the undefined cases, the verdict."""
	head = Text(name, style=ACCENT)
	if report.project is not None:
		head.append(f" · {short_path(report.project)}", style="dim")
	lines = [head]
	if report.checks:
		passed, counted = report.conformity_score
		section = Text("\n" + t("The project"), style="bold")
		section.append_text(score(passed, counted))
		lines.append(section)
		lines += check_lines(report.checks)
	if report.error is not None:
		title, detail = report.error
		lines.append(Text("\n✗ " + title, style="bold red"))
		if detail:
			lines.append(Panel(Text(detail), border_style="red"))
	grouped = suites(report.results)
	if grouped:
		passed, total = report.test_score
		section = Text("\n" + t("The tests"), style="bold")
		section.append_text(score(passed, total))
		lines.append(section)
		for suite, results in grouped:
			lines += suite_lines(suite, results)
	if report.bench:
		lines.append(Text("\n" + t("Benchmarks"), style="bold"))
		lines += bench_lines(report)
	info = [result for result in report.results if result.suite == "info"]
	if info:
		lines.append(Text("\n" + t("Undefined cases, not counted"), style="bold"))
		for result in info:
			line = leader(result.name.split("/", 1)[-1])
			line.append(" " + result.detail, style="cyan")
			lines.append(line)
	lines.append(Text())
	lines.append(verdict(report))
	lines.append(Text("\n" + t(DISCLAIMER), style="dim italic"))
	return lines

def verdict(report):
	"""✓ OK or ✗ KO, with the scores."""
	text = Text("✓ OK" if report.passed else "✗ KO", style="bold green" if report.passed else "bold red")
	scores = []
	if report.checks:
		scores.append(t("project {passed}/{total}", passed=report.conformity_score[0], total=report.conformity_score[1]))
	if report.results:
		scores.append(t("tests {passed}/{total}", passed=report.test_score[0], total=report.test_score[1]))
	scores += [f"{size}: {t(bench.level) if bench.level else t('not validated')}" for size, bench in report.bench.items()]
	if scores:
		text.append("  " + " · ".join(scores))
	return text

class Progress:
	"""What the run has done so far, from its events: for a spinner or a header."""

	def __init__(self):
		self.step = ""
		self.phase = ""
		self.checks = 0
		self.total = 0
		self.done = 0
		self.bad = 0

	def update(self, kind, data):
		if kind == "step":
			self.step = data["step"]
		elif kind == "phase":
			self.phase = data["phase"]
		elif kind == "check":
			self.checks += 1
		elif kind == "plan":
			self.total = data["tests"]
		elif kind == "test":
			self.done += 1
			self.bad += data["status"] not in ("PASS", "INFO")

	def text(self, name="pushterator"):
		if self.step == "subject":
			return t("{name} · the project: {count} checks", name=name, count=self.checks)
		if self.step == "tests":
			filled = round(24 * self.done / self.total) if self.total else 0
			bar = "━" * filled + "─" * (24 - filled)
			return t("{name} · {phase} · tests {done}/{total} {bar} {bad} KO", name=name,
				phase=t(PHASES.get(self.phase, self.phase)), done=self.done, total=self.total, bar=bar, bad=self.bad)
		return t("{name} is starting…", name=name)
