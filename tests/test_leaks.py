"""Leaks and memory errors, with valgrind, on a few cases."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from pswap.suite import judge_all

PROGRAMS = {
	"clean": "int\tmain(void)\n{\n\treturn (0);\n}\n",
	"leaky": "#include <stdlib.h>\nint\tmain(void)\n{\n\tchar\t*p = malloc(42);\n\tp[0] = 0;\n\treturn (p[0]);\n}\n",
	"use_after_free": ("#include <stdlib.h>\nint\tmain(void)\n{\n\tint\t*p = malloc(4);\n\t*p = 1;\n\tfree(p);\n"
		"\treturn (*p == 2);\n}\n"),
}

@unittest.skipUnless(shutil.which("valgrind") and shutil.which("cc"), "valgrind or cc missing")
class TestLeaks(unittest.TestCase):

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.folder = Path(folder.name)

	def program(self, name):
		source = self.folder / f"{name}.c"
		source.write_text(PROGRAMS[name])
		binary = self.folder / name
		# Built in its folder, from its bare name: valgrind then says "use_after_free.c:7" wherever the folder is
		# (from a full path under /tmp, it says "tmpXXXX/use_after_free.c:7").
		subprocess.run(["cc", "-g", "-o", name, source.name], cwd=self.folder, check=True)
		return binary

	def results(self, name):
		return judge_all(self.program(name), seed=1, runs=1, steps=("leaks",), valgrind="valgrind")

	def test_no_leak(self):
		results = self.results("clean")
		self.assertTrue(results)
		self.assertEqual({r.status for r in results}, {"PASS"})

	def test_a_leak(self):
		results = self.results("leaky")
		self.assertEqual({r.status for r in results}, {"LEAK"})
		self.assertIn("42 bytes", results[0].detail)

	def test_a_use_after_free(self):
		results = self.results("use_after_free")
		self.assertEqual({r.status for r in results}, {"MEMERR"})
		self.assertIn("Invalid read", results[0].detail)
		# Where: the function and the line, from the debug information (-g).
		self.assertIn("main (use_after_free.c:", results[0].detail)

	def test_no_valgrind_no_step(self):
		self.assertEqual(judge_all(self.program("clean"), seed=1, runs=1, steps=("leaks",)), [])

if __name__ == "__main__":
	unittest.main()
