"""Running the program of the student: its output, its errors, a crash, a timeout."""

import stat
import tempfile
import unittest
from pathlib import Path

from pswap.run import run_program

def script(folder, name, body):
	path = Path(folder) / name
	path.write_text("#!/usr/bin/env python3\nimport os, sys, time\n" + body)
	path.chmod(path.stat().st_mode | stat.S_IXUSR)
	return path

class TestRunProgram(unittest.TestCase):

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.folder = folder.name

	def test_the_output_the_errors_and_the_code(self):
		program = script(self.folder, "p", "print(' '.join(sys.argv[1:]))\nsys.stderr.write('oops\\n')\nsys.exit(3)\n")
		run = run_program(program, ["2", "1"])
		self.assertEqual((run.stdout, run.stderr, run.code), ("2 1\n", "oops\n", 3))
		self.assertIsNone(run.signal)
		self.assertFalse(run.timed_out)

	def test_the_arguments_are_given_as_they_are(self):
		program = script(self.folder, "p", "print(repr(sys.argv[1:]))\n")
		self.assertEqual(run_program(program, ["3 2 1", "", "-0"]).stdout, "['3 2 1', '', '-0']\n")

	def test_the_input(self):
		program = script(self.folder, "p", "print(sys.stdin.read().upper(), end='')\n")
		self.assertEqual(run_program(program, [], stdin="sa\nra\n").stdout, "SA\nRA\n")

	def test_a_crash_gives_its_signal(self):
		program = script(self.folder, "p", "os.kill(os.getpid(), 11)\n")
		self.assertEqual(run_program(program, []).signal, "SIGSEGV")

	def test_a_timeout(self):
		program = script(self.folder, "p", "time.sleep(10)\n")
		run = run_program(program, [], timeout=0.5)
		self.assertTrue(run.timed_out)

	def test_a_program_that_cannot_start(self):
		run = run_program(Path(self.folder) / "nothing", [])
		self.assertIsNotNone(run.failed)

if __name__ == "__main__":
	unittest.main()
