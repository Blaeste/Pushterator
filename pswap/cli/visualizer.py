"""The visualizer: the stacks a and b drawn as bars, the operations of push_swap played one by one.

Each number is a bar as high as its rank, in the colors of the logo; with
more numbers than columns, neighbours share a column. Space plays or
pauses, ← and → go one operation back or forward, + and - change the
speed, s changes the size (5, 100, 500), n gives another list.
"""

import random

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.screen import Screen
from textual.widgets import Static

from pswap.i18n import N_, t
from pswap.run import run_program
from pswap.stacks import Stacks, parse_operations

GRADIENT = ["#5eead4", "#67e8f9", "#7dd3fc", "#93c5fd", "#a5b4fc", "#c4b5fd", "#d8b4fe"]
PARTS = "▁▂▃▄▅▆▇"
# Operations a second, from the slowest to the fastest.
SPEEDS = (2, 5, 15, 40, 100, 250, 600, 1500, 4000)
SIZES = (5, 100, 500)
FRAMES = 30

def draw_stack(ranks, size, width, height, column=1):
	"""`height` lines drawing a stack: a bar per number (its rank out of `size`), the top of the stack on the left.

	With more numbers than `width` columns, neighbours share a column (the
	mean of their ranks). `column`: the width of a bar, in characters.
	"""
	if len(ranks) * column > width and ranks:
		groups = width // column or 1
		buckets = [ranks[len(ranks) * i // groups:len(ranks) * (i + 1) // groups] for i in range(groups)]
		ranks = [sum(bucket) / len(bucket) for bucket in buckets if bucket]
	levels = [round((rank + 1) * height * 8 / max(size, 1)) for rank in ranks]
	colors = [GRADIENT[min(len(GRADIENT) - 1, int(rank * len(GRADIENT) / max(size, 1)))] for rank in ranks]
	lines = []
	for row in range(height):
		floor = (height - 1 - row) * 8
		line = Text()
		for level, color in zip(levels, colors):
			filled = level - floor
			cell = "█" if filled >= 8 else (PARTS[filled - 1] if filled > 0 else " ")
			line.append(cell * column, style=color)
		lines.append(line)
	return lines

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
		("s", "size", "Another size"),
		("n", "new", "Another list"),
		("escape", "back", "Back"),
	]

	def __init__(self, program, numbers, timeout=30):
		super().__init__()
		self.program = program
		self.numbers = list(numbers)
		self.timeout = timeout
		self.operations = None
		self.error = None
		self.index = 0
		self.playing = False
		self.speed = SPEEDS.index(40) if len(self.numbers) > 10 else SPEEDS.index(5)
		self.budget = 0.0
		self.stacks = Stacks(self.numbers)
		self.rng = random.Random()

	def compose(self) -> ComposeResult:
		yield Static(id="viz-header")
		yield Static(id="viz-a")
		yield Static(id="viz-b")
		yield Static(id="viz-status")
		yield Static(id="viz-hints")

	def on_mount(self):
		self.query_one("#viz-header").border_title = " 42pal · pushterator · visualizer "
		self.query_one("#viz-a").border_title = " a "
		self.query_one("#viz-b").border_title = " b "
		from pswap.cli.tui import hints
		self.query_one("#viz-hints", Static).update(hints([("space", N_("play")), ("←→", N_("step")),
			("+-", N_("speed")), ("s", N_("size")), ("n", N_("another list")), ("esc", N_("back"))]))
		self.set_interval(1 / FRAMES, self.tick)
		self.load()

	@work(thread=True, exclusive=True)
	def load(self):
		"""push_swap on the numbers: its operations, or why there are none."""
		run = run_program(self.program, [str(number) for number in self.numbers], timeout=self.timeout)
		operations, wrong = parse_operations(run.stdout)
		if run.failed or run.timed_out or run.signal:
			error = run.failed or (t("more than {seconds} s", seconds=self.timeout) if run.timed_out else run.signal)
		elif wrong is not None:
			error = t("line {line}: {found} is not an operation", line=wrong[0], found=repr(wrong[1]))
		elif "Error" in run.stderr:
			error = t("push_swap says Error")
		else:
			error = None
		self.app.call_from_thread(self.loaded, operations, error)

	def loaded(self, operations, error):
		self.error = error
		self.operations = operations
		self.ranks = {number: rank for rank, number in enumerate(sorted(self.numbers))}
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
			self.index = 0
			self.forward(target)
		self.draw()

	def action_speed(self, step):
		self.speed = max(0, min(len(SPEEDS) - 1, self.speed + step))
		self.draw()

	def action_restart(self):
		self.stacks = Stacks(self.numbers)
		self.index = 0
		self.budget = 0.0
		self.playing = False
		self.draw()

	def action_size(self):
		size = len(self.numbers)
		self.new_numbers(SIZES[(SIZES.index(size) + 1) % len(SIZES)] if size in SIZES else SIZES[0])

	def action_new(self):
		self.new_numbers(len(self.numbers))

	def new_numbers(self, size):
		self.numbers = self.rng.sample(range(-10000, 10000), size)
		self.operations = None
		self.playing = False
		self.stacks = Stacks(self.numbers)
		self.index = 0
		self.draw()
		self.load()

	def action_back(self):
		self.app.pop_screen()

	def on_resize(self, event):
		self.draw()

	def draw(self):
		header = Text(t("{count} numbers", count=len(self.numbers)), style="bold #e0e7ff")
		header.append("   " + t("speed {speed} operations/s", speed=SPEEDS[self.speed]), style="#9ca3af")
		self.query_one("#viz-header", Static).update(header)
		status = self.query_one("#viz-status", Static)
		if self.operations is None:
			status.update(Text(t("push_swap is sorting…"), style="#fbbf24"))
			return
		width = max(10, self.size.width - 6)
		height = max(3, (self.size.height - 11) // 2)
		size = len(self.numbers)
		column = max(1, min(6, width // max(size, 1)))
		ranks = getattr(self, "ranks", {})
		for name, stack in (("#viz-a", self.stacks.a), ("#viz-b", self.stacks.b)):
			lines = draw_stack([ranks.get(number, 0) for number in stack], size, width, height, column)
			text = Text()
			for number, line in enumerate(lines):
				text.append_text(line)
				if number < len(lines) - 1:
					text.append("\n")
			self.query_one(name, Static).update(text)
		total = len(self.operations)
		line = Text(t("operation {index}/{total}", index=self.index, total=total), style="bold")
		if self.index:
			line.append(f"   {self.operations[self.index - 1]}", style="bold #a5b4fc")
		line.append("   " + t("a: {a} · b: {b}", a=len(self.stacks.a), b=len(self.stacks.b)), style="#9ca3af")
		if self.error:
			line.append("   ✗ " + self.error, style="bold red")
		elif self.index == total:
			line.append("   ✓ " + t("sorted") if self.stacks.sorted else "   ✗ " + t("not sorted"),
				style="bold green" if self.stacks.sorted else "bold red")
		elif not self.playing:
			line.append("   " + t("paused"), style="dim")
		status.update(line)
