"""The whole run: the project, then the tests, the benchmarks summed up; the JSON and the events for 42pal."""

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from pswap import __version__
from pswap.engine import test_project
from pswap.report import to_json
from tests.fakes import PROGRAM

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "pushterator"

# A Makefile that "builds" push_swap by copying the fake one: the Makefile checks have something to check.
MAKEFILE = """NAME = push_swap

all: $(NAME)

$(NAME): fake.py
\tcp fake.py $(NAME)
\tchmod +x $(NAME)

clean:
\trm -f fake.o

fclean: clean
\trm -f $(NAME)

re: fclean all

.PHONY: all clean fclean re
"""

def make_fake_project(folder, mode="good", makefile=MAKEFILE):
	"""A push_swap project whose Makefile copies the fake push_swap, with the README the subject asks for."""
	from tests.test_project import GOOD_README
	project = Path(folder) / "push_swap"
	project.mkdir()
	(project / "fake.py").write_text(PROGRAM % mode)
	(project / "Makefile").write_text(makefile)
	(project / "README.md").write_text(GOOD_README)
	return project

OPTIONS = dict(seed=5, runs=1, timeout=10, valgrind=None, norminette="no-norminette")

class EngineTestCase(unittest.TestCase):

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.folder = Path(folder.name)

class TestTheRun(EngineTestCase):

	def test_the_project_then_the_tests(self):
		report = test_project(make_fake_project(self.folder), **OPTIONS)
		self.assertIsNone(report.error)
		checks = {check.key: check.status for check in report.checks}
		self.assertEqual(checks["make.build"], "OK")
		names = [result.name for result in report.results]
		self.assertIn("errors/duplicate", names)
		self.assertIn("bench_500/run_1", names)

	def test_the_benchmarks_summed_up(self):
		report = test_project(make_fake_project(self.folder), **dict(OPTIONS, runs=2))
		bench = report.bench[100]
		self.assertEqual(bench.runs, 2)
		self.assertLessEqual(bench.best, bench.average)
		self.assertLessEqual(bench.average, bench.worst)
		# The level of the worst run: a radix sort is good, not excellent.
		self.assertEqual((bench.level, report.bench[500].level), ("good", "good"))
		self.assertTrue(report.passed)

	def test_a_selection_sort_does_not_validate_500(self):
		report = test_project(make_fake_project(self.folder, "simple_only"), **OPTIONS)
		self.assertIsNone(report.bench[500].level)
		self.assertFalse(report.passed)

	def test_a_project_that_does_not_build(self):
		project = make_fake_project(self.folder)
		(project / "fake.py").unlink()
		report = test_project(project, **OPTIONS)
		self.assertIn("push_swap", report.error[0])
		self.assertEqual(report.results, [])
		self.assertFalse(report.passed)

	def test_a_folder_that_does_not_exist(self):
		report = test_project(self.folder / "nothing", **OPTIONS)
		self.assertIn("not found", report.error[0])

	def test_the_events_for_a_display_in_real_time(self):
		events = []
		test_project(make_fake_project(self.folder), on_event=lambda kind, data: events.append((kind, data)),
			**dict(OPTIONS, steps=("errors", "sorted")))
		kinds = [kind for kind, _ in events]
		self.assertEqual(kinds[0], "start")
		steps = [data["step"] for kind, data in events if kind == "step"]
		self.assertEqual(steps, ["subject", "tests"])
		plan = [data["tests"] for kind, data in events if kind == "plan"]
		tests = [data for kind, data in events if kind == "test"]
		self.assertEqual(plan, [len(tests)])
		phases = [data["phase"] for kind, data in events if kind == "phase"]
		self.assertEqual(phases, ["errors", "sorted"])
		self.assertLess(kinds.index("check"), kinds.index("plan"))

class TestTheJson(EngineTestCase):

	def test_format_1_with_the_benchmarks(self):
		report = test_project(make_fake_project(self.folder), **OPTIONS)
		path = self.folder / "out.json"
		to_json(report, path, lang="en")
		data = json.loads(path.read_text())
		self.assertEqual((data["format"], data["tester"], data["version"]), (1, "pushterator", __version__))
		self.assertIsNone(data["error"])
		self.assertEqual(set(data["conformity"][0]), {"key", "group", "label", "status", "detail"})
		test = next(test for test in data["tests"] if test["name"] == "size_3/3_2_1")
		self.assertEqual({"name", "status", "detail", "ms", "ops"} - set(test), set())
		self.assertEqual(data["bench"]["100"]["runs"], 1)
		# 42pal shows the notes: the benchmarks are in them.
		# The benchmarks are drawn from the suites (a row with its levels), no longer said in the notes.
		self.assertEqual(data["notes"], [])
		bench = next(row for row in data["suites"] if row["key"] == "bench_100")
		self.assertEqual((bench["name"], bench["group"], bench["short"], bench["unit"]),
			("100 numbers", "Benchmarks", "100", "operations"))
		self.assertEqual(bench["levels"][0], {"key": "excellent", "name": "excellent", "under": 700})
		errors = next(row for row in data["suites"] if row["key"] == "errors")
		self.assertEqual((errors["name"], errors["group"]), ("errors", "Suites"))
		# The benchmarks last, after --bench.
		self.assertEqual([row["key"] for row in data["suites"]][-2:], ["bench_100", "bench_500"])
		self.assertNotIn("levels", errors)

class TestTheCommandLine(EngineTestCase):

	def run_cli(self, *args):
		return subprocess.run([str(LAUNCHER), *args], capture_output=True, text=True, timeout=300)

	def test_the_text_report_and_the_exit_code(self):
		project = make_fake_project(self.folder, "simple_only")
		done = self.run_cli(str(project), "--plain", "--runs", "1", "--no-valgrind", "--no-color")
		self.assertEqual(done.returncode, 1, done.stderr)
		self.assertIn("Benchmarks", done.stdout)
		self.assertIn("make builds push_swap", done.stdout)
		self.assertIn("✗ KO", done.stdout)
		self.assertIn("not validated", done.stdout)

	def test_the_json_and_the_stream(self):
		project = make_fake_project(self.folder)
		path = self.folder / "out.json"
		done = self.run_cli(str(project), "--stream", "--json", str(path), "--runs", "1", "--no-valgrind")
		events = [json.loads(line) for line in done.stdout.splitlines()]
		self.assertEqual(events[0]["event"], "start")
		self.assertIn("test", {event["event"] for event in events})
		self.assertEqual(json.loads(path.read_text())["format"], 1)

	def test_a_folder_that_does_not_exist_is_a_usage_error(self):
		done = self.run_cli(str(self.folder / "nothing"), "--plain")
		self.assertEqual(done.returncode, 2)

	def test_a_file_that_cannot_be_read_is_an_error(self):
		"""In each output, with each file and why, the exit code of an error; the temporary folder is removed."""
		project = make_fake_project(self.folder)
		os.mkfifo(project / "pipe")
		title, lines = "Unreadable file in the project: pipe", ["pipe: a named pipe"]
		if os.geteuid() != 0:
			(project / "secret.c").touch(0o000)
			# A folder that can be listed but not entered (chmod -R 644 .).
			(project / "srcs").mkdir()
			(project / "srcs" / "a.c").touch()
			(project / "srcs").chmod(0o644)
			self.addCleanup((project / "srcs").chmod, 0o700)
			title = "3 unreadable files in the project: pipe, secret.c, srcs/a.c"
			lines += ["secret.c: Permission denied", "srcs/a.c: Permission denied"]
		temporary = self.folder / "tmp"
		temporary.mkdir()
		path = self.folder / "out.json"
		for mode in ("--plain", "--stream"):
			with self.subTest(mode):
				done = subprocess.run([str(LAUNCHER), str(project), mode, "--json", str(path), "--no-valgrind", "--no-color"],
					capture_output=True, text=True, timeout=300, env=dict(os.environ, TMPDIR=str(temporary)))
				self.assertEqual((done.returncode, done.stderr), (1, ""))
				error = json.loads(path.read_text())["error"]
				self.assertEqual((error["title"], error["detail"].splitlines()[:-1]), (title, lines))
				if mode == "--plain":
					self.assertIn(title, done.stdout)
				else:
					events = [json.loads(line) for line in done.stdout.splitlines()]
					self.assertEqual([event["event"] for event in events], ["start", "error"])
					self.assertEqual(events[-1]["title"], title)
				self.assertEqual(list(temporary.iterdir()), [])

	def test_only_some_steps(self):
		project = make_fake_project(self.folder)
		done = self.run_cli(str(project), "--plain", "--no-valgrind", "--only", "errors,sorted", "--no-color")
		self.assertEqual(done.returncode, 0, done.stdout)
		self.assertIn("errors", done.stdout)
		self.assertNotIn("size_3", done.stdout)

if __name__ == "__main__":
	unittest.main()

class TestTheLanguage(EngineTestCase):

	def test_the_report_in_french(self):
		project = make_fake_project(self.folder)
		done = subprocess.run([str(LAUNCHER), str(project), "--plain", "--no-valgrind", "--only", "errors", "--lang", "fr",
			"--no-color"], capture_output=True, text=True, timeout=300)
		self.assertIn("Le sujet", done.stdout)
		self.assertIn("erreurs", done.stdout)
		self.assertIn("make compile push_swap", done.stdout)

	def test_lang_then_pal42_lang_then_the_language_of_42pal(self):
		from types import SimpleNamespace
		from pswap import i18n
		from pswap.cli.main import choose_language
		self.addCleanup(i18n.set_language, "en")
		settings = self.folder / "settings.json"
		settings.write_text(json.dumps({"language": "fr"}))
		self.assertEqual(choose_language(SimpleNamespace(lang=None), settings, environ={}), "fr")
		self.assertEqual(choose_language(SimpleNamespace(lang=None), settings, environ={"PAL42_LANG": "en"}), "en")
		self.assertEqual(choose_language(SimpleNamespace(lang="fr"), self.folder / "none", environ={}), "fr")
		self.assertEqual(choose_language(SimpleNamespace(lang=None), self.folder / "none", environ={}), "en")
