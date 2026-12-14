"""The visualizer: push_swap at work, the stacks a and b drawn as columns of bars.

Each number is a horizontal bar as long as its rank, in the colors of the
logo, two numbers a line (half blocks); with more numbers than room,
neighbours share a bar. The numbers the last operation moved shine. On the
side: the operation now, the last ones, the count of each, and the
disorder of a as it falls. Space plays or pauses, ← and → step, + and -
change the speed, 1 to 4 sort the same numbers again with --simple,
--medium, --complex or --adaptive, s changes the size, d the disorder, n
gives another list.
"""

import random

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.containers import Horizontal
from textual.screen import Screen
from textual.widgets import Static

import re

from pswap import scale
from pswap.disorder import disorder, with_disorder
from pswap.i18n import N_, t
from pswap.run import run_program, too_long_text
from pswap.stacks import OPERATIONS, Stacks, parse_operations

GRADIENT = ["#5eead4", "#67e8f9", "#7dd3fc", "#93c5fd", "#a5b4fc", "#c4b5fd", "#d8b4fe"]
LIT = "#ffffff"
# Operations a second, from the slowest to the fastest.
SPEEDS = (2, 5, 15, 40, 100, 250, 600, 1500, 4000)
SIZES = (5, 10, 50, 100, 500)
STRATEGIES = ("simple", "medium", "complex", "adaptive")
# The disorders d goes through: low, medium (for the adaptive strategy), random, reversed.
DISORDERS = (0.1, 0.35, 0.5, 1.0)
FRAMES = 30
# The color of each family of operations.
FAMILIES = {"s": "#f9a8d4", "p": "#fbbf24", "r": "#67e8f9", "rr": "#c4b5fd"}

def family_color(operation):
	if operation.startswith("rr") and len(operation) == 3:
		return FAMILIES["rr"]
	return FAMILIES["r"] if operation in ("ra", "rb", "rr") else FAMILIES[operation[0]]

def _color(rank, size):
	return GRADIENT[min(len(GRADIENT) - 1, int(rank * len(GRADIENT) / max(size, 1)))]

def draw_column(ranks, size, width, height, lit=()):
	"""`height` lines drawing a stack, its top first: two numbers a line, each a bar as long as its rank.

	ranks: the rank of each number (0 for the smallest, out of `size`). With
	more numbers than 2 × height, neighbours share a bar (the mean of their
	ranks). lit: the places in the stack of the numbers that shine.
	"""
	bars = []
	room = height * 2
	if len(ranks) > room:
		for i in range(room):
			group = range(len(ranks) * i // room, len(ranks) * (i + 1) // room)
			if group:
				mean = sum(ranks[place] for place in group) / len(group)
				bars.append((mean, any(place in lit for place in group)))
	else:
		bars = [(rank, place in lit) for place, rank in enumerate(ranks)]
	bars += [None] * (room - len(bars))
	lines = []
	for row in range(height):
		upper, lower = bars[row * 2], bars[row * 2 + 1]
		line = Text()
		cells = []
		for x in range(width):
			up = upper is not None and x < round((upper[0] + 1) * width / max(size, 1))
			down = lower is not None and x < round((lower[0] + 1) * width / max(size, 1))
			up_color = (LIT if upper[1] else _color(upper[0], size)) if up else None
			down_color = (LIT if lower[1] else _color(lower[0], size)) if down else None
			if up and down:
				cells.append(("▀", f"{up_color} on {down_color}"))
			elif up:
				cells.append(("▀", up_color))
			elif down:
				cells.append(("▄", down_color))
			else:
				cells.append((" ", ""))
		# Neighbours of the same look in one piece: fewer spans to draw.
		for char, style in cells:
			if line.spans and line.spans[-1].style == style and line.plain.endswith(char) and style:
				line.append(char, style=style)
			else:
				line.append(char, style=style or None)
		lines.append(line)
	return lines

def _clock(seconds):
	"""Seconds as m:ss."""
	seconds = int(seconds)
	return f"{seconds // 60}:{seconds % 60:02d}"

def _moved(operation):
	"""The places in a and in b of the numbers an operation moved: the top ones, or the bottom one for rra."""
	a = {"sa": {0, 1}, "ss": {0, 1}, "pa": {0}, "ra": {-1}, "rr": {-1}, "rra": {0}, "rrr": {0}}.get(operation, set())
	b = {"sb": {0, 1}, "ss": {0, 1}, "pb": {0}, "rb": {-1}, "rr": {-1}, "rrb": {0}, "rrr": {0}}.get(operation, set())
	return a, b

class VisualizerScreen(Screen):
	"""push_swap at work on `numbers`, played operation by operation."""

	BINDINGS = [
		("space", "play", "Play or pause"),
		("right", "step(1)", "Forward"),
		("left", "step(-1)", "Back"),
		("plus", "speed(1)", "Faster"),
		("equals_sign", "speed(1)", "Faster"),
		("minus", "speed(-1)", "Slower"),
		("home", "restart", "From the start"),
		("1", "strategy('simple')", "--simple"),
		("2", "strategy('medium')", "--medium"),
		("3", "strategy('complex')", "--complex"),
		("4", "strategy('adaptive')", "--adaptive"),
		("s", "size", "Another size"),
		("d", "disorder", "Another disorder"),
		("n", "new", "Another list"),
		("escape", "back", "Back"),
	]

	def __init__(self, program, numbers, timeout=30, leave=False):
		super().__init__()
		# leave: Esc leaves the app (the visualizer alone, opened by 42pal).
		self.leave = leave
		self.program = program
		self.numbers = list(numbers)
		self.timeout = timeout
		self.strategy = None
		self.operations = None
		self.error = None
		self.index = 0
		self.playing = False
		self.speed = SPEEDS.index(40) if len(self.numbers) > 10 else SPEEDS.index(5)
		self.budget = 0.0
		self.stacks = Stacks(self.numbers)
		self.counts = dict.fromkeys(OPERATIONS, 0)
		self.ranks = {}
		self.start_disorder = disorder(self.numbers)
		self.target = None
		self.rng = random.Random()
		# The recap: the time push_swap took, what it says of itself with --bench, the most numbers b held.
		self.run_ms = None
		self.reported = None
		self.b_most = 0

	def compose(self) -> ComposeResult:
		yield Static(id="viz-header")
		with Horizontal(id="viz-body"):
			yield Static(id="viz-a")
			yield Static(id="viz-b")
			yield Static(id="viz-now")
		yield Static(id="viz-hints")

	def on_mount(self):
		self.query_one("#viz-header").border_title = " 42pal · pushterator · visualizer "
		self.query_one("#viz-a").border_title = " a "
		self.query_one("#viz-b").border_title = " b "
		self.query_one("#viz-now").border_title = f" {t('now')} "
		from pswap.cli.tui import hints
		self.query_one("#viz-hints", Static).update(hints([("space", N_("play")), ("←→", N_("step")),
			("+-", N_("speed")), ("1-4", N_("strategy")), ("s", N_("size")), ("d", N_("disorder")),
			("n", N_("another list")), ("esc", N_("back"))]))
		self.set_interval(1 / FRAMES, self.tick)
		self.load()

	@work(thread=True, exclusive=True)
	def load(self):
		"""push_swap on the numbers (with the strategy chosen): its operations, or why there are none."""
		args = ([f"--{self.strategy}"] if self.strategy else []) + [str(number) for number in self.numbers]
		run = run_program(self.program, args, timeout=self.timeout, text=True)
		# Too much output is never read.
		operations, wrong = ([], None) if run.too_long else parse_operations(run.stdout)
		if run.failed or run.too_long or run.timed_out or run.signal:
			error = run.failed or (too_long_text(run.too_long) if run.too_long else
				t("more than {seconds} s", seconds=self.timeout) if run.timed_out else run.signal)
		elif wrong is not None:
			error = t("line {line}: {found} is not an operation", line=wrong[0], found=repr(wrong[1]))
		elif "Error" in run.stderr:
			error = t("push_swap says Error")
		else:
			error = None
		self.app.call_from_thread(self.loaded, operations, error, run.ms)
		# What push_swap says of itself with --bench, when it knows it.
		reported = ""
		if error is None:
			bench = run_program(self.program, ["--bench", *args], timeout=self.timeout, text=True)
			found_class = re.search(r"O\s*\([^)]*\)", bench.stderr)
			strategy = re.search(r"strateg\w*\s*[:=]?\s*([^\n]*)", bench.stderr, re.IGNORECASE)
			name = strategy.group(1) if strategy else ""
			if found_class:
				# The name without the class, nor what was around it: "adaptive (O(n log n))", "simple / O(n^2)".
				name = re.sub(r"\(\s*\)", "", name.replace(found_class.group(0), "")).strip(" /-·,:")
				reported = (name + " " if name else "") + found_class.group(0)
		self.app.call_from_thread(self.got_report, reported)

	def got_report(self, reported):
		self.reported = reported
		self.draw()

	def loaded(self, operations, error, ms=None):
		self.run_ms = ms
		self.reported = None
		self.error = error
		self.operations = operations
		self.ranks = {number: rank for rank, number in enumerate(sorted(self.numbers))}
		self.start_disorder = disorder(self.numbers)
		self.action_restart()

	def tick(self):
		if not self.playing or self.operations is None:
			return
		self.budget += SPEEDS[self.speed] / FRAMES
		steps = int(self.budget)
		if steps:
			self.budget -= steps
			self.forward(steps)
		if self.index >= len(self.operations):
			self.playing = False
		self.draw()

	def forward(self, count):
		for operation in self.operations[self.index:self.index + count]:
			self.stacks.apply(operation)
			self.counts[operation] += 1
			self.b_most = max(self.b_most, len(self.stacks.b))
		self.index = min(len(self.operations), self.index + count)

	def action_play(self):
		if self.operations is None:
			return
		if self.index >= len(self.operations):
			self.action_restart()
		self.playing = not self.playing
		self.draw()

	def action_step(self, step):
		if self.operations is None:
			return
		self.playing = False
		if step > 0:
			self.forward(step)
		else:
			# Back: played again from the start, up to one operation before.
			target = max(0, self.index + step)
			self.stacks = Stacks(self.numbers)
			self.counts = dict.fromkeys(OPERATIONS, 0)
			self.index = 0
			self.b_most = 0
			self.forward(target)
		self.draw()

	def action_speed(self, step):
		self.speed = max(0, min(len(SPEEDS) - 1, self.speed + step))
		self.draw()

	def action_restart(self):
		self.stacks = Stacks(self.numbers)
		self.counts = dict.fromkeys(OPERATIONS, 0)
		self.b_most = 0
		self.index = 0
		self.budget = 0.0
		self.playing = False
		self.draw()

	def action_strategy(self, strategy):
		"""The same numbers sorted again with another selector of the subject."""
		self.strategy = strategy
		self.reload()

	def action_size(self):
		size = len(self.numbers)
		size = SIZES[(SIZES.index(size) + 1) % len(SIZES)] if size in SIZES else SIZES[0]
		self.new_numbers(size, self.target)

	def action_disorder(self):
		target = DISORDERS[(DISORDERS.index(self.target) + 1) % len(DISORDERS)] if self.target in DISORDERS else DISORDERS[0]
		self.new_numbers(len(self.numbers), target)

	def action_new(self):
		self.new_numbers(len(self.numbers), self.target)

	def new_numbers(self, size, target=None):
		self.target = target
		if target is None:
			self.numbers = self.rng.sample(range(-10000, 10000), size)
		else:
			self.numbers = with_disorder(self.rng, size, target, -10000, 10000)
		self.reload()

	def reload(self):
		self.operations = None
		self.reported = None
		self.run_ms = None
		self.b_most = 0
		self.playing = False
		self.stacks = Stacks(self.numbers)
		self.counts = dict.fromkeys(OPERATIONS, 0)
		self.index = 0
		self.draw()
		self.load()

	def action_back(self):
		if self.leave:
			self.app.exit()
		else:
			self.app.pop_screen()

	def on_resize(self, event):
		self.draw()

	def draw(self):
		header = Text(t("{count} numbers", count=len(self.numbers)), style="bold #e0e7ff")
		header.append("   " + (f"--{self.strategy}" if self.strategy else t("default strategy")), style="bold #a5b4fc")
		header.append("   " + t("disorder {disorder:.2f}%", disorder=self.start_disorder * 100), style="#9ca3af")
		if self.operations is not None:
			header.append("   " + t("{count} operations", count=len(self.operations)), style="bold #e0e7ff")
		header.append("   " + t("speed {speed} operations/s", speed=SPEEDS[self.speed]), style="#9ca3af")
		self.query_one("#viz-header", Static).update(header)
		now = self.query_one("#viz-now", Static)
		if self.operations is None:
			now.update(Text(t("push_swap is sorting…"), style="#fbbf24"))
			return
		last = self.operations[self.index - 1] if self.index else None
		lit_a, lit_b = _moved(last) if last else (set(), set())
		size = len(self.numbers)
		for name, stack, lit in (("#viz-a", self.stacks.a, lit_a), ("#viz-b", self.stacks.b, lit_b)):
			widget = self.query_one(name, Static)
			width = max(4, widget.size.width - 4)
			height = max(2, widget.size.height - 2)
			places = {len(stack) + place if place < 0 else place for place in lit}
			lines = draw_column([self.ranks.get(number, 0) for number in stack], size, width, height, places)
			text = Text()
			for number, line in enumerate(lines):
				text.append_text(line)
				if number < len(lines) - 1:
					text.append("\n")
			widget.update(text)
		now.update(self.side(last))

	def recap(self, total):
		"""The recap: push_swap, per number and its level, what it says of itself, the playback, the disorder, the stacks."""
		size = len(self.numbers)
		rows = []
		ms = t("{ms} ms", ms=self.run_ms) if self.run_ms is not None else "…"
		rows.append((t("push_swap"), Text(f"{ms} · {t('{count} operations', count=total)}", style="#e0e7ff")))
		per = Text(f"{total / max(size, 1):.1f}", style="#e0e7ff")
		if size in scale.LEVELS:
			level = scale.level(size, total)
			from pswap.cli.display import LEVEL_STYLES
			per.append(" · ")
			per.append(t(level) if level else t("not validated"), style=LEVEL_STYLES[level])
		rows.append((t("per number"), per))
		if self.reported:
			rows.append((t("says"), Text(self.reported, style="#c4b5fd")))
		speed = SPEEDS[self.speed]
		rows.append((t("playback"), Text(f"{_clock(self.index / speed)} / {_clock(total / speed)}", style="#e0e7ff")))
		rows.append((t("disorder"), Text(f"{self.start_disorder * 100:.2f}% → {disorder(list(self.stacks.a)) * 100:.2f}%",
			style="#e0e7ff")))
		rows.append((t("stacks"), Text(t("a {a} · b {b} · b at most {most}", a=len(self.stacks.a), b=len(self.stacks.b),
			most=self.b_most), style="#e0e7ff")))
		text = Text()
		for label, value in rows:
			text.append(f"{label:11}", style="#6b7280")
			text.append_text(value)
			text.append("\n")
		return text

	def side(self, last):
		"""The side panel: the operation now, the progress, the last ones, the count of each, the disorder of a."""
		total = len(self.operations)
		text = Text()
		if self.error:
			text.append("✗ " + self.error + "\n\n", style="bold red")
		text.append(f" {last or '·'} ", style=f"bold reverse {family_color(last)}" if last else "bold #4b5563")
		text.append("   " + t("operation {index}/{total}", index=self.index, total=total) + "\n", style="bold")
		filled = round(24 * self.index / total) if total else 24
		text.append("━" * filled, style="#a5b4fc")
		text.append("─" * (24 - filled) + "\n", style="#2a2f3a")
		for operation in self.operations[max(0, self.index - 12):self.index]:
			text.append(operation + " ", style=family_color(operation))
		text.append("\n\n")
		most = max(self.counts.values()) or 1
		for operation in OPERATIONS:
			count = self.counts[operation]
			text.append(f"{operation:4}", style=family_color(operation))
			text.append(f"{count:6} ", style="#e0e7ff" if count else "#4b5563")
			text.append("▇" * round(10 * count / most) + "\n", style=family_color(operation))
		text.append("\n")
		text.append_text(self.recap(total))
		text.append("\n")
		if self.index == total and not self.error:
			text.append("✓ " + t("sorted") if self.stacks.sorted else "✗ " + t("not sorted"),
				style="bold green" if self.stacks.sorted else "bold red")
		elif not self.playing:
			text.append(t("paused"), style="dim")
		return text


def prepare(folder):
	"""push_swap built on a copy of `folder`: (the copy, the program or None, why not or None)."""
	from pswap.project import Workspace
	workspace = Workspace(folder)
	status, output = workspace.make()
	program = workspace.program("push_swap")
	if program is None:
		why = t("make does not build push_swap: the tests cannot run.")
		tail = "\n".join(output.strip().splitlines()[-12:])
		return workspace, None, why + ("\n" + tail if status != 0 and tail else "")
	return workspace, program, None

class VisualizerApp(App):
	"""The visualizer alone, full screen: ./pushterator <folder> --visualize. Esc leaves."""

	CSS_PATH = ["tui.tcss", "visualizer.tcss"]
	ENABLE_COMMAND_PALETTE = False
	TITLE = "pushterator"
	BINDINGS = [("ctrl+c", "quit", "Quit"), ("ctrl+q", "quit", "Quit")]

	def __init__(self, program, numbers):
		super().__init__()
		self.program = program
		self.numbers = numbers

	def on_mount(self):
		self.push_screen(VisualizerScreen(self.program, self.numbers, leave=True))

def run_visualizer(args):
	"""Build push_swap on a copy of the folder, then the visualizer; return the exit code."""
	from pathlib import Path

	from rich.console import Console
	console = Console(highlight=False)
	folder = Path(args.folder).expanduser() if args.folder else Path.cwd()
	if not folder.is_dir():
		Console(stderr=True).print(t("Folder not found: {path}", path=folder), markup=False)
		return 2
	console.print(t("Building push_swap…"), style="#fbbf24")
	workspace, program, error = prepare(folder.resolve())
	try:
		if program is None:
			console.print(error, markup=False)
			return 1
		VisualizerApp(program, random.sample(range(-10000, 10000), args.size)).run()
		return 0
	finally:
		workspace.cleanup()
