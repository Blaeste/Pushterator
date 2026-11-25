"""The project: built on a copy, its Makefile checked, the norm when norminette is there."""

import os
import stat
import tempfile
import unittest
from pathlib import Path

from pswap.project import Workspace, check_project

GOOD_MAKEFILE = """NAME = push_swap
CC = cc
CFLAGS = -Wall -Wextra -Werror
SRCS = main.c
OBJS = $(SRCS:.c=.o)

all: $(NAME)

$(NAME): $(OBJS)
\t$(CC) $(CFLAGS) $(OBJS) -o $(NAME)

%.o: %.c
\t$(CC) $(CFLAGS) -c $< -o $@

bonus: checker

checker: bonus.o
\t$(CC) $(CFLAGS) bonus.o -o checker

clean:
\trm -f $(OBJS) bonus.o

fclean: clean
\trm -f $(NAME) checker

re: fclean all

.PHONY: all clean fclean re bonus
"""

def make_project(folder, makefile=GOOD_MAKEFILE, name="push_swap_project"):
	"""A small C project: a main that does nothing, and the Makefile given."""
	project = Path(folder) / name
	project.mkdir()
	(project / "main.c").write_text("int\tmain(void)\n{\n\treturn (0);\n}\n")
	(project / "bonus.c").write_text("int\tmain(void)\n{\n\treturn (0);\n}\n")
	(project / "Makefile").write_text(makefile)
	return project

def fake_norminette(folder, output, code):
	path = Path(folder) / "norminette"
	path.write_text(f"#!/bin/sh\necho '{output}'\nexit {code}\n")
	path.chmod(path.stat().st_mode | stat.S_IXUSR)
	return path

class ProjectTestCase(unittest.TestCase):

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.folder = Path(folder.name)

	def check(self, project, norminette=None):
		workspace = Workspace(project)
		self.addCleanup(workspace.cleanup)
		result = check_project(workspace, norminette=norminette or str(self.folder / "no-norminette"))
		return workspace, result, {check.key: check for check in result.checks}

class TestAGoodProject(ProjectTestCase):

	def test_every_check_passes_and_push_swap_is_built_on_a_copy(self):
		project = make_project(self.folder)
		workspace, result, checks = self.check(project)
		for key in ("make.build", "make.name", "make.rules", "make.flags", "make.cc", "make.relink", "make.clean",
				"make.fclean", "make.re", "bonus.checker"):
			self.assertEqual(checks[key].status, "OK", (key, checks[key].detail))
		self.assertTrue(os.access(result.push_swap, os.X_OK))
		self.assertTrue(os.access(result.checker, os.X_OK))
		self.assertNotEqual(result.push_swap.parent, project)
		# The project itself is never touched.
		self.assertEqual(sorted(path.name for path in project.iterdir()), ["Makefile", "bonus.c", "main.c"])

	def test_the_norm_is_skipped_without_norminette(self):
		_, _, checks = self.check(make_project(self.folder))
		self.assertEqual(checks["norm"].status, "SKIP")

	def test_the_norm_with_norminette(self):
		project = make_project(self.folder)
		_, _, checks = self.check(project, norminette=str(fake_norminette(self.folder, "main.c: OK!", 0)))
		self.assertEqual(checks["norm"].status, "OK")
		_, _, checks = self.check(make_project(self.folder, name="other"),
			norminette=str(fake_norminette(self.folder, "main.c: Error!", 1)))
		self.assertEqual(checks["norm"].status, "KO")
		self.assertIn("main.c: Error!", checks["norm"].detail)

class TestBrokenProjects(ProjectTestCase):

	def test_no_makefile(self):
		project = make_project(self.folder)
		(project / "Makefile").unlink()
		_, result, checks = self.check(project)
		self.assertEqual(checks["make.build"].status, "KO")
		self.assertIsNone(result.push_swap)

	def test_a_compile_error_gives_the_output(self):
		project = make_project(self.folder)
		(project / "main.c").write_text("int main(void) { return (0) }\n")
		_, result, checks = self.check(project)
		self.assertEqual(checks["make.build"].status, "KO")
		self.assertIn("main.c", checks["make.build"].detail)
		self.assertIsNone(result.push_swap)

	def test_a_relink(self):
		makefile = GOOD_MAKEFILE.replace(".PHONY: all clean fclean re bonus", ".PHONY: all clean fclean re bonus $(NAME)")
		_, _, checks = self.check(make_project(self.folder, makefile))
		self.assertEqual(checks["make.relink"].status, "KO")

	def test_missing_flags_and_another_compiler(self):
		makefile = GOOD_MAKEFILE.replace("CC = cc", "CC = gcc").replace("CFLAGS = -Wall -Wextra -Werror", "CFLAGS = -Wall")
		_, _, checks = self.check(make_project(self.folder, makefile))
		self.assertEqual(checks["make.flags"].status, "KO")
		self.assertIn("-Wextra", checks["make.flags"].detail)
		self.assertEqual(checks["make.cc"].status, "KO")

	def test_missing_rules_and_another_name(self):
		makefile = GOOD_MAKEFILE.replace("re: fclean all", "").replace("NAME = push_swap", "NAME = swap")
		_, result, checks = self.check(make_project(self.folder, makefile))
		self.assertEqual(checks["make.rules"].status, "KO")
		self.assertIn("re", checks["make.rules"].detail)
		self.assertEqual(checks["make.name"].status, "KO")

	def test_clean_that_removes_the_program(self):
		makefile = GOOD_MAKEFILE.replace("\trm -f $(OBJS) bonus.o", "\trm -f $(OBJS) bonus.o $(NAME)")
		_, _, checks = self.check(make_project(self.folder, makefile))
		self.assertEqual(checks["make.clean"].status, "KO")

	def test_no_bonus_rule(self):
		makefile = GOOD_MAKEFILE.replace("bonus: checker\n", "").replace(" bonus\n", "\n")
		_, result, checks = self.check(make_project(self.folder, makefile))
		self.assertEqual(checks["bonus.checker"].status, "SKIP")
		self.assertIsNone(result.checker)

if __name__ == "__main__":
	unittest.main()

GOOD_README = """*This project has been created as part of the 42 curriculum by alice, bob.*

## Description
Sorts numbers with two stacks.

## Instructions
make, then ./push_swap 3 2 1

## Resources
Articles on sorting. AI was used to review the README.

## Algorithms
A selection sort in O(n^2), chunks in O(n√n), a radix sort in O(n log n), and an adaptive strategy:
below a disorder of 0.2 the selection sort, below 0.5 the chunks, else the radix sort.
"""

class TestTheReadme(ProjectTestCase):

	def checks_with(self, readme):
		project = make_project(self.folder)
		if readme is not None:
			(project / "README.md").write_text(readme)
		_, _, checks = self.check(project)
		return checks

	def test_a_good_readme(self):
		checks = self.checks_with(GOOD_README)
		for key in ("readme.exists", "readme.first_line", "readme.learners", "readme.sections", "readme.ai",
				"readme.algorithms", "readme.adaptive"):
			self.assertEqual(checks[key].status, "OK", (key, checks[key].detail))

	def test_no_readme(self):
		self.assertEqual(self.checks_with(None)["readme.exists"].status, "KO")

	def test_the_first_line(self):
		checks = self.checks_with(GOOD_README.replace("*This project", "This project", 1))
		self.assertEqual(checks["readme.first_line"].status, "KO")

	def test_one_learner_only(self):
		checks = self.checks_with(GOOD_README.replace("alice, bob", "alice"))
		self.assertEqual(checks["readme.learners"].status, "WARN")

	def test_a_missing_section(self):
		checks = self.checks_with(GOOD_README.replace("## Instructions", "## How"))
		self.assertEqual(checks["readme.sections"].status, "KO")
		self.assertIn("Instructions", checks["readme.sections"].detail)

	def test_no_ai_no_algorithms_no_thresholds(self):
		readme = GOOD_README.replace("AI was used to review the README.", "").split("## Algorithms")[0]
		checks = self.checks_with(readme)
		self.assertEqual(checks["readme.ai"].status, "WARN")
		self.assertEqual(checks["readme.algorithms"].status, "WARN")
		self.assertEqual(checks["readme.adaptive"].status, "WARN")

class TestTheCode(ProjectTestCase):

	def checks_with(self, main):
		project = make_project(self.folder)
		(project / "main.c").write_text(main)
		_, _, checks = self.check(project)
		return checks

	def test_no_global_and_allowed_functions(self):
		checks = self.checks_with("#include <unistd.h>\n#include <stdlib.h>\nint\tmain(void)\n{\n\tchar\t*p = malloc(1);\n"
			"\tfree(p);\n\twrite(1, \"\", 0);\n\treturn (0);\n}\n")
		self.assertEqual(checks["code.globals"].status, "OK")
		self.assertEqual(checks["code.externals"].status, "OK", checks["code.externals"].detail)

	def test_a_global_variable(self):
		checks = self.checks_with("int\tg_count;\nstatic int\tg_hidden = 3;\nint\tmain(void)\n{\n\treturn (g_count + g_hidden);\n}\n")
		self.assertEqual(checks["code.globals"].status, "KO")
		self.assertIn("g_count", checks["code.globals"].detail)
		self.assertIn("g_hidden", checks["code.globals"].detail)

	def test_a_forbidden_function(self):
		checks = self.checks_with("#include <stdio.h>\nint\tmain(void)\n{\n\tprintf(\"%d\\n\", 42);\n\treturn (0);\n}\n")
		self.assertEqual(checks["code.externals"].status, "KO")
		self.assertIn("printf", checks["code.externals"].detail)
