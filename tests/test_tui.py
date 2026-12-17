"""The full screen: the logo and the folder, then the run live, then the report."""

import asyncio
import functools
import tempfile
import threading
import unittest
from pathlib import Path

import pswap.cli  # noqa: F401  (puts vendor/ in Python's path)
from textual.widgets import Input

from pswap.cli.tui import HomeScreen, TesterApp, RunScreen
from pswap.engine import Report
from pswap.project import Check
from pswap.suite import Result
from tests.test_engine import make_fake_project

OPTIONS = dict(seed=5, runs=1, timeout=10, valgrind=None, norminette="", steps=None)

def screen_test(method):
	"""Run an async test with asyncio.run (IsolatedAsyncioTestCase makes textual slow)."""
	@functools.wraps(method)
	def run(self):
		asyncio.run(method(self))
	return run

def log_text(screen):
	return "\n".join(line.text for line in screen.query_one("#log").lines)

def rendered(widget):
	return str(widget.render())

class TuiTestCase(unittest.TestCase):

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.folder = Path(folder.name)
		self.project = make_fake_project(self.folder)
		self.settings = self.folder / "settings.json"

	def app(self, folder=None, run=None):
		app = TesterApp(OPTIONS, folder=folder, projects_root=self.folder, settings=self.settings, run=run)
		app.animation_level = "none"
		return app

	async def wait(self, pilot, condition, what):
		for _ in range(300):
			await pilot.pause(0.05)
			if condition():
				return
		self.fail(f"never: {what}")

	async def wait_report(self, pilot):
		await self.wait(pilot, lambda: isinstance(pilot.app.screen, RunScreen) and not pilot.app.screen.busy
			and pilot.app.screen.report is not None, "the report")
		return pilot.app.screen

class TestHome(TuiTestCase):

	@screen_test
	async def test_the_logo_and_the_project_found(self):
		app = self.app()
		async with app.run_test(size=(110, 40)) as pilot:
			screen = app.screen
			self.assertIsInstance(screen, HomeScreen)
			self.assertTrue(screen.query(".logo"))
			await self.wait(pilot, lambda: any(path == self.project for _, path in screen.entry_labels()), "found")

	@screen_test
	async def test_escape_quits(self):
		app = self.app()
		async with app.run_test(size=(110, 40)) as pilot:
			await pilot.press("escape")
			await pilot.pause()
		self.assertFalse(app.is_running)

class TestTheRun(TuiTestCase):

	@screen_test
	async def test_the_project_chosen_runs_then_the_report(self):
		app = self.app()
		async with app.run_test(size=(110, 40)) as pilot:
			screen = app.screen
			await self.wait(pilot, lambda: any(path == self.project for _, path in screen.entry_labels()), "found")
			await pilot.press("down", "enter")
			run = await self.wait_report(pilot)
			text = log_text(run)
			self.assertIn("Benchmarks", text)
			self.assertIn("make builds push_swap", text)
			self.assertIn("100: good", rendered(run.query_one("#header")))
			self.assertIn("100", rendered(run.query_one("#suites")))
			self.assertEqual(run.query_one("#header").border_title, " 42pal · pushterator ")

	@screen_test
	async def test_a_folder_given_runs_at_once_and_is_kept(self):
		app = self.app(folder=self.project)
		async with app.run_test(size=(110, 40)) as pilot:
			await self.wait_report(pilot)
		from pswap.find import last_project
		self.assertEqual(last_project(self.settings), str(self.project))

	@screen_test
	async def test_a_folder_that_is_a_link_loop(self):
		"""On Python 3.10, Path.resolve() raises on a link loop: given, it runs as it is; typed, there is no folder."""
		loop = self.folder / "loop"
		loop.symlink_to("loop")
		folders = []

		def run(folder, on_event):
			folders.append(folder)
			return Report(project=folder)

		async with self.app(folder=loop, run=run).run_test(size=(110, 40)) as pilot:
			await self.wait_report(pilot)
		self.assertEqual(folders, [loop])
		app = self.app()
		async with app.run_test(size=(110, 40)) as pilot:
			screen = app.screen
			screen.query_one("#folder", Input).value = str(loop)
			await pilot.pause()
			await pilot.press("enter")
			await pilot.pause()
			self.assertIs(app.screen, screen)
			self.assertIn("No folder here", rendered(screen.query_one("#folder-status")))

	@screen_test
	async def test_r_runs_again_and_f_chooses_another_folder(self):
		app = self.app(folder=self.project)
		async with app.run_test(size=(110, 40)) as pilot:
			run = await self.wait_report(pilot)
			first = run.report
			await pilot.press("r")
			await self.wait(pilot, lambda: run.report is not first and not run.busy, "again")
			await pilot.press("f")
			await pilot.pause()
			self.assertIsInstance(app.screen, HomeScreen)

class TestTheVisualizer(TuiTestCase):

	@screen_test
	async def test_v_shows_the_worst_benchmark_of_100(self):
		from pswap.cli.visualizer import VisualizerScreen
		app = self.app(folder=self.project)
		async with app.run_test(size=(110, 40)) as pilot:
			run = await self.wait_report(pilot)
			await pilot.press("v")
			await self.wait(pilot, lambda: isinstance(app.screen, VisualizerScreen) and app.screen.operations, "the play")
			viz = app.screen
			self.assertEqual(len(viz.numbers), 100)
			worst = max((r for r in run.report.results if r.name.startswith("bench_100/")), key=lambda r: r.ops)
			self.assertEqual(len(viz.operations), worst.ops)
			await pilot.press("escape")
			await pilot.pause()
			self.assertIs(app.screen, run)

class TestLive(TuiTestCase):

	@screen_test
	async def test_what_comes_shows_at_once(self):
		release = threading.Event()
		self.addCleanup(release.set)

		def run(folder, on_event):
			on_event("start", {"tester": "pushterator", "version": "1", "lang": "en"})
			on_event("step", {"step": "subject"})
			on_event("check", {"key": "make.relink", "group": "Makefile", "label": "No relink", "status": "KO",
				"detail": "a second make builds again"})
			from pswap.names import suite_rows
			on_event("plan", {"tests": 4, "suites": suite_rows([("size_3", 3), ("bench_100", 1)])})
			on_event("step", {"step": "tests"})
			on_event("phase", {"phase": "small"})
			on_event("test", {"name": "size_3/3_2_1", "status": "FAIL", "detail": "4 operations: 3 at most", "ms": 1})
			on_event("phase", {"phase": "bench"})
			on_event("test", {"name": "bench_100/run_1", "status": "PASS", "detail": "650 operations: 5/5", "ms": 1,
				"ops": 650, "points": 5})
			release.wait(10)
			return Report(checks=[Check("make.relink", "Makefile", "No relink", "KO")],
				results=[Result("size_3/3_2_1", "FAIL", "4 operations: 3 at most", ops=4)], project=folder)

		app = self.app(folder=self.project, run=run)
		async with app.run_test(size=(110, 40)) as pilot:
			await self.wait(pilot, lambda: isinstance(app.screen, RunScreen)
				and "2/4" in rendered(app.screen.query_one("#activity")), "the counter")
			screen = app.screen
			self.assertIn("1 KO", rendered(screen.query_one("#activity")))
			text = log_text(screen)
			self.assertIn("No relink", text)
			self.assertIn("4 operations: 3 at most", text)
			panel = rendered(screen.query_one("#suites"))
			self.assertIn("worst 650", panel)
			self.assertIn("3 numbers", panel)
			# The failure live with the name of its suite, like 42pal shows it.
			self.assertIn("3 numbers · 3_2_1", text)
			self.assertTrue(screen.busy)
			release.set()
			await self.wait_report(pilot)

if __name__ == "__main__":
	unittest.main()

class TestThePanel(unittest.TestCase):
	"""The panel of the suites: a cell a test, a bar a run of the benchmarks; 42pal draws the same from the JSON."""

	def test_cells_and_bars(self):
		from pswap.cli.display import suites_panel
		from pswap.names import suite_rows
		rows = suite_rows([("size_3", 3), ("bench_100", 3)])
		text = suites_panel(rows, {"size_3": [(True, 2), (False, 9)], "bench_100": [(True, 650), (True, 1800)]})
		lines = text.plain.splitlines()
		self.assertEqual(lines[:2], ["Suites", " 3 numbers ■■■ 1/2"])
		self.assertIn(" 100 numbers   pass", lines)
		self.assertIn(" best 650 · average 1225 · worst 1800", lines)
		self.assertIn(" excellent <700 · good <1500 · pass <2000", lines)
		# Two bars: 650 is excellent (green), 1800 only passes (yellow).
		bars = [str(span.style) for span in text.spans if text.plain[span.start:span.end] in ("▃", "█")]
		self.assertEqual(bars, ["#4ade80", "#fbbf24"])

	def test_a_benchmark_waiting(self):
		from pswap.cli.display import suites_panel
		from pswap.names import suite_rows
		self.assertIn("waiting…", suites_panel(suite_rows([("bench_500", 10)]), {}).plain)

class TestTheDisclaimer(TuiTestCase):
	"""The home screen and the report say it is a helper tool: it does not cover every test of the evaluation."""

	@screen_test
	async def test_at_the_bottom_of_the_home_screen(self):
		app = self.app()
		async with app.run_test(size=(110, 40)) as pilot:
			await pilot.pause()
			self.assertIn("not an oracle", rendered(app.screen.query_one(".disclaimer")))

	def test_at_the_end_of_the_report(self):
		from pswap.cli.display import report_lines
		lines = report_lines(Report(project=self.project))
		self.assertIn("not an oracle", lines[-1].plain)

class TestTheCounter(unittest.TestCase):
	"""The counter of a run (display.Progress): a warning is to look at, not a failure, like in the panel and the verdict."""

	def test_a_warning_is_not_counted_as_ko(self):
		from pswap.cli.display import Progress
		progress = Progress()
		progress.update("step", {"step": "tests"})
		progress.update("plan", {"tests": 4})
		for status in ("PASS", "WARN", "INFO", "FAIL"):
			progress.update("test", {"name": "size_3/run", "status": status, "detail": "", "ms": 1})
		self.assertEqual((progress.done, progress.bad), (4, 1))
		self.assertTrue(progress.text().endswith(" 1 KO"), progress.text())

class TestTheNotes(TuiTestCase):
	"""What tester.notes says besides the tests (Pushterator: nothing) closes the report, in yellow, before the verdict."""

	def test_after_the_undefined_cases_before_the_verdict(self):
		from unittest import mock

		from pswap import tester
		from pswap.cli.display import report_lines
		self.assertEqual(tester.notes(Report(project=self.project)), [])
		with mock.patch.object(tester, "notes", return_value=["a note"]):
			lines = report_lines(Report(project=self.project))
		self.assertEqual([line.plain for line in lines[-4:-2]], ["! a note", ""])
		self.assertEqual(str(lines[-4].style), "yellow")
		self.assertTrue(lines[-2].plain.startswith("✓ OK"))
