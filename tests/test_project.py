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
