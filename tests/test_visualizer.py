"""The visualizer: the stacks a and b drawn, the operations of push_swap played one by one."""

import asyncio
import functools
import tempfile
import unittest
from pathlib import Path

import pswap.cli  # noqa: F401  (puts vendor/ in Python's path)
from pswap.cli.tui import PushteratorApp
from pswap.cli.visualizer import VisualizerScreen, draw_stack
from tests.fakes import make_push_swap

def screen_test(method):
	@functools.wraps(method)
	def run(self):
		asyncio.run(method(self))
	return run

class TestDrawing(unittest.TestCase):

	def test_a_bar_per_number_as_high_as_its_rank(self):
		lines = draw_stack([0, 3, 1, 2], size=4, width=10, height=4)
		self.assertEqual(len(lines), 4)
		# The highest number fills its column; the smallest is the lowest bar.
		self.assertEqual(lines[0].plain[1], "█")
		self.assertNotEqual(lines[0].plain[0], "█")
		self.assertEqual(lines[-1].plain[:4].strip() != "", True)

	def test_more_numbers_than_columns_are_grouped(self):
		lines = draw_stack(list(range(500)), size=500, width=100, height=6)
		self.assertLessEqual(max(len(line.plain) for line in lines), 100)

	def test_an_empty_stack(self):
		lines = draw_stack([], size=10, width=20, height=3)
		self.assertEqual([line.plain.strip() for line in lines], ["", "", ""])

class TestTheScreen(unittest.TestCase):

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.program = make_push_swap(folder.name)

	def app(self):
		app = PushteratorApp({}, projects_root=Path(self.program).parent, settings=Path(self.program).parent / "s.json")
		app.animation_level = "none"
		return app

	async def open(self, pilot, numbers):
		screen = VisualizerScreen(self.program, numbers)
		pilot.app.push_screen(screen)
		for _ in range(100):
			await pilot.pause(0.05)
			if screen.operations is not None:
				return screen
		self.fail("push_swap never answered")

	@screen_test
	async def test_step_by_step_then_play_until_sorted(self):
		app = self.app()
		async with app.run_test(size=(110, 40)) as pilot:
			screen = await self.open(pilot, [5, 1, 4, 2, 3])
			total = len(screen.operations)
			self.assertGreater(total, 0)
			self.assertEqual(screen.index, 0)
			await pilot.press("right", "right")
			self.assertEqual(screen.index, 2)
			await pilot.press("left")
			self.assertEqual(screen.index, 1)
			await pilot.press("space")
			for _ in range(200):
				await pilot.pause(0.05)
				if screen.index == total:
					break
			self.assertEqual(screen.index, total)
			self.assertIn("sorted", str(screen.query_one("#viz-status").render()))

	@screen_test
	async def test_the_speed_and_a_new_list(self):
		app = self.app()
		async with app.run_test(size=(110, 40)) as pilot:
			screen = await self.open(pilot, [3, 2, 1])
			speed = screen.speed
			await pilot.press("plus")
			self.assertGreater(screen.speed, speed)
			first = list(screen.numbers)
			await pilot.press("n")
			for _ in range(100):
				await pilot.pause(0.05)
				if screen.numbers != first and screen.operations is not None:
					break
			self.assertNotEqual(screen.numbers, first)
			await pilot.press("escape")
			await pilot.pause()
			self.assertNotIsInstance(app.screen, VisualizerScreen)

if __name__ == "__main__":
	unittest.main()
