"""The visualizer: the stacks as columns of bars, what happens now, the strategy and the disorder to choose."""

import asyncio
import functools
import tempfile
import unittest
from pathlib import Path

import pswap.cli  # noqa: F401  (puts vendor/ in Python's path)
from pswap.cli.tui import PushteratorApp
from pswap.cli.visualizer import VisualizerScreen, draw_column
from tests.fakes import make_push_swap

def screen_test(method):
	@functools.wraps(method)
	def run(self):
		asyncio.run(method(self))
	return run

def rendered(widget):
	return str(widget.render())

class TestDrawing(unittest.TestCase):

	def test_two_numbers_a_line_as_long_as_their_rank(self):
		lines = draw_column([0, 3, 1, 2], size=4, width=8, height=2)
		self.assertEqual(len(lines), 2)
		# The first line: rank 0 (2 cells) above rank 3 (8 cells).
		self.assertEqual(lines[0].plain, "▀▀▄▄▄▄▄▄")
		self.assertEqual(lines[1].plain, "▀▀▀▀▄▄  ")

	def test_more_numbers_than_lines_are_grouped(self):
		lines = draw_column(list(range(500)), size=500, width=30, height=20)
		self.assertEqual(len(lines), 20)
		self.assertTrue(all(len(line.plain) <= 30 for line in lines))

	def test_an_empty_stack(self):
		self.assertEqual([line.plain.strip() for line in draw_column([], size=10, width=20, height=3)], ["", "", ""])

	def test_the_numbers_just_moved_stand_out(self):
		lines = draw_column([1, 0], size=2, width=4, height=1, lit={0})
		styles = {str(span.style) for span in lines[0].spans}
		self.assertTrue(any("#ffffff" in style for style in styles))

class TestTheScreen(unittest.TestCase):

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.program = make_push_swap(folder.name)

	def app(self):
		app = PushteratorApp({}, projects_root=Path(self.program).parent, settings=Path(self.program).parent / "s.json")
		app.animation_level = "none"
		return app

	async def ready(self, pilot, screen):
		for _ in range(100):
			await pilot.pause(0.05)
			if screen.operations is not None:
				return
		self.fail("push_swap never answered")

	async def open(self, pilot, numbers):
		screen = VisualizerScreen(self.program, numbers)
		pilot.app.push_screen(screen)
		await self.ready(pilot, screen)
		return screen

	@screen_test
	async def test_step_by_step_then_play_until_sorted(self):
		app = self.app()
		async with app.run_test(size=(120, 40)) as pilot:
			screen = await self.open(pilot, [5, 1, 4, 2, 3, 9, 7])
			total = len(screen.operations)
			self.assertGreater(total, 0)
			await pilot.press("right", "right")
			self.assertEqual(screen.index, 2)
			self.assertEqual(sum(screen.counts.values()), 2)
			await pilot.press("left")
			self.assertEqual(screen.index, 1)
			await pilot.press("space")
			for _ in range(200):
				await pilot.pause(0.05)
				if screen.index == total:
					break
			self.assertEqual(screen.index, total)
			self.assertIn("sorted", rendered(screen.query_one("#viz-now")))
			self.assertIn("0.00%", rendered(screen.query_one("#viz-now")))

	@screen_test
	async def test_the_recap_of_the_run(self):
		app = self.app()
		async with app.run_test(size=(120, 44)) as pilot:
			screen = await self.open(pilot, list(range(100, 0, -1)))
			for _ in range(100):
				await pilot.pause(0.05)
				if screen.reported is not None:
					break
			now = rendered(screen.query_one("#viz-now"))
			total = len(screen.operations)
			self.assertIn(" ms", now)
			self.assertIn(f"{total} ", now)
			self.assertIn(f"{total / 100:.1f}", now)
			# The level of the subject, for 100 numbers.
			self.assertIn("good", now)
			# What push_swap says of itself with --bench.
			self.assertIn("O(n log n)", now)
			self.assertIn("0:00", now)
			self.assertIn("100.00%", now)
			await pilot.press("right", "right", "right")
			from pswap.stacks import Stacks
			stacks, most = Stacks(screen.numbers), 0
			for operation in screen.operations[:3]:
				stacks.apply(operation)
				most = max(most, len(stacks.b))
			self.assertEqual(screen.b_most, most)

	@screen_test
	async def test_another_strategy_on_the_same_numbers(self):
		app = self.app()
		async with app.run_test(size=(120, 40)) as pilot:
			numbers = [9, 3, 7, 1, 8, 2, 6, 5, 4, 0]
			screen = await self.open(pilot, numbers)
			await pilot.press("1")
			await self.ready(pilot, screen)
			self.assertEqual(screen.strategy, "simple")
			self.assertEqual(screen.numbers, numbers)
			self.assertIn("simple", rendered(screen.query_one("#viz-header")))
			simple = len(screen.operations)
			await pilot.press("3")
			await self.ready(pilot, screen)
			self.assertIn("complex", rendered(screen.query_one("#viz-header")))
			self.assertNotEqual(len(screen.operations), simple)

	@screen_test
	async def test_the_speed_the_size_and_the_disorder(self):
		app = self.app()
		async with app.run_test(size=(120, 40)) as pilot:
			screen = await self.open(pilot, [3, 2, 1])
			speed = screen.speed
			await pilot.press("plus")
			self.assertGreater(screen.speed, speed)
			await pilot.press("s")
			await self.ready(pilot, screen)
			self.assertNotEqual(len(screen.numbers), 3)
			await pilot.press("d")
			await self.ready(pilot, screen)
			self.assertIn("disorder", rendered(screen.query_one("#viz-header")))
			await pilot.press("escape")
			await pilot.pause()
			self.assertNotIsInstance(app.screen, VisualizerScreen)

if __name__ == "__main__":
	unittest.main()

class TestTheVisualizerAlone(unittest.TestCase):
	"""./pushterator <folder> --visualize: push_swap built on a copy, then the visualizer at once (for 42pal)."""

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.folder = Path(folder.name)

	def test_built_on_a_copy(self):
		from pswap.cli.visualizer import prepare
		from tests.test_engine import make_fake_project
		project = make_fake_project(self.folder)
		workspace, program, error = prepare(project)
		self.addCleanup(workspace.cleanup)
		self.assertIsNone(error)
		self.assertTrue(program.is_file())
		self.assertNotEqual(program.parent, project)

	def test_a_project_that_does_not_build(self):
		from pswap.cli.visualizer import prepare
		from tests.test_engine import make_fake_project
		project = make_fake_project(self.folder)
		(project / "fake.py").unlink()
		workspace, program, error = prepare(project)
		self.addCleanup(workspace.cleanup)
		self.assertIsNone(program)
		self.assertIn("push_swap", error)

	@screen_test
	async def test_escape_leaves_the_app(self):
		from pswap.cli.visualizer import VisualizerApp
		app = VisualizerApp(make_push_swap(self.folder), [3, 1, 2])
		app.animation_level = "none"
		async with app.run_test(size=(120, 40)) as pilot:
			await pilot.pause(0.3)
			self.assertIsInstance(app.screen, VisualizerScreen)
			await pilot.press("escape")
			await pilot.pause()
		self.assertFalse(app.is_running)

	def test_a_folder_that_does_not_exist(self):
		import subprocess
		launcher = Path(__file__).resolve().parent.parent / "pushterator"
		done = subprocess.run([str(launcher), str(self.folder / "nothing"), "--visualize"], capture_output=True, text=True)
		self.assertEqual(done.returncode, 2)
