"""The project: built on a copy, its Makefile checked, the norm when norminette is there."""

import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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

GOOD = "int\tmain(void)\n{\n\treturn (0);\n}\n"
BAD = "/* BAD_NORM */\n" + GOOD
# A fake norminette: Error! for each file that holds BAD_NORM, OK! for the others; the files given, in a log.
JUDGE = """#!/bin/sh
code=0
for file in "$@"; do
	echo "$file" >> "LOG"
	if grep -q BAD_NORM "$file"; then echo "$file: Error!"; code=1; else echo "$file: OK!"; fi
done
exit $code
"""
GIT_LABEL = "Norminette on the .c and .h files git would push"
ALL_LABEL = "Norminette on all the .c and .h files"

@unittest.skipUnless(shutil.which("git"), "git is not installed")
class TestTheNormOfWhatGitWouldPush(ProjectTestCase):
	"""In a git repository, the norm of the files git would push only; without git, of every .c and .h."""
	name = "push_swap"

	def setUp(self):
		super().setUp()
		self.folder = self.folder.resolve()
		# git reads neither the config of the user nor a repository above the folder of the test.
		patcher = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
			"XDG_CONFIG_HOME": str(self.folder), "GIT_CEILING_DIRECTORIES": str(self.folder)})
		patcher.start()
		self.addCleanup(patcher.stop)
		for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):
			os.environ.pop(name, None)

	def project(self, files, inside=""):
		"""A project with `files` ({path: text}), in self.folder/<inside>/<name>."""
		project = self.folder / inside / self.name
		for name, text in files.items():
			(project / name).parent.mkdir(parents=True, exist_ok=True)
			(project / name).write_text(text)
		return project

	def git(self, folder, *args):
		subprocess.run(["git", "-C", str(folder), "-c", "user.name=test", "-c", "user.email=test@example.com",
			"-c", "protocol.file.allow=always", *args], check=True, capture_output=True)

	def norm(self, project):
		"""The norm check, and the files the norminette was given, relative to the copy."""
		log = self.folder / "checked"
		norminette = self.folder / "norminette"
		norminette.write_text(JUDGE.replace("LOG", str(log)))
		norminette.chmod(norminette.stat().st_mode | stat.S_IXUSR)
		workspace, _, checks = self.check(project, norminette=str(norminette))
		check = checks["norm"]
		lines = log.read_text().splitlines() if log.exists() else []
		return check, sorted(Path(line).relative_to(workspace.path).as_posix() for line in lines)

	def test_an_ignored_file_is_not_checked(self):
		project = self.project({"main.c": GOOD, "header.h": GOOD, ".gitignore": "test_main.c\nscratch/\n",
			"test_main.c": BAD, "scratch/try.c": BAD, "scratch/try.h": BAD})
		self.git(project, "init")
		self.git(project, "add", "main.c", ".gitignore")
		check, checked = self.norm(project)
		self.assertEqual((check.status, check.label), ("OK", GIT_LABEL), check.detail)
		self.assertEqual(checked, ["header.h", "main.c"])

	def test_an_untracked_file_not_ignored_is_checked(self):
		project = self.project({"main.c": GOOD, "test_main.c": BAD})
		self.git(project, "init")
		self.git(project, "add", "main.c")
		check, checked = self.norm(project)
		self.assertEqual((check.status, check.label), ("KO", GIT_LABEL))
		self.assertIn("test_main.c: Error!", check.detail)
		self.assertEqual(checked, ["main.c", "test_main.c"])

	def test_a_tracked_file_is_checked_even_if_ignored(self):
		project = self.project({"main.c": GOOD, ".gitignore": "*_test.c\ngone.c\n", "main_test.c": BAD, "gone.c": GOOD})
		self.git(project, "init")
		self.git(project, "add", "-f", "main.c", "main_test.c", "gone.c")
		# Tracked, but no longer there: never given to the norminette.
		(project / "gone.c").unlink()
		check, checked = self.norm(project)
		self.assertEqual((check.status, check.label), ("KO", GIT_LABEL))
		self.assertIn("main_test.c: Error!", check.detail)
		self.assertEqual(checked, ["main.c", "main_test.c"])

	def test_a_project_in_a_folder_of_a_repository(self):
		project = self.project({"main.c": GOOD, "tests/test.c": BAD}, inside="cursus")
		(self.folder / "cursus" / ".gitignore").write_text(f"{self.name}/tests/\n")
		(self.folder / "cursus" / "other").mkdir()
		(self.folder / "cursus" / "other" / "other.c").write_text(BAD)
		self.git(self.folder / "cursus", "init")
		check, checked = self.norm(project)
		self.assertEqual((check.status, check.label), ("OK", GIT_LABEL), check.detail)
		self.assertEqual(checked, ["main.c"])

	def test_a_repository_cloned_inside_is_not_checked(self):
		project = self.project({"main.c": GOOD, "some_tester/tester.c": BAD})
		self.git(project / "some_tester", "init")
		self.git(project / "some_tester", "add", "tester.c")
		self.git(project, "init")
		check, checked = self.norm(project)
		self.assertEqual((check.status, check.label), ("OK", GIT_LABEL), check.detail)
		self.assertEqual(checked, ["main.c"])

	def test_the_files_of_a_submodule_are_checked(self):
		library = self.folder / "library"
		library.mkdir()
		(library / "ft_lib.c").write_text(BAD)
		self.git(library, "init")
		self.git(library, "add", "ft_lib.c")
		self.git(library, "commit", "-m", "library")
		project = self.project({"main.c": GOOD})
		self.git(project, "init")
		self.git(project, "submodule", "add", str(library), "lib")
		check, checked = self.norm(project)
		self.assertEqual((check.status, check.label), ("KO", GIT_LABEL))
		self.assertIn("lib/ft_lib.c: Error!", check.detail)
		self.assertEqual(checked, ["lib/ft_lib.c", "main.c"])

	def test_without_git_every_file_is_checked(self):
		project = self.project({"main.c": GOOD, ".gitignore": "test_main.c\n", "test_main.c": BAD,
			"scratch/try.c": BAD, ".hidden/hidden.c": BAD})
		check, checked = self.norm(project)
		self.assertEqual((check.status, check.label), ("KO", ALL_LABEL))
		self.assertIn("test_main.c: Error!", check.detail)
		self.assertEqual(checked, ["main.c", "scratch/try.c", "test_main.c"])

	def test_when_git_fails_every_file_is_checked(self):
		project = self.project({"main.c": GOOD, ".gitignore": "test_main.c\n", "test_main.c": BAD})
		self.git(project, "init")
		bin_folder = self.folder / "bin"
		bin_folder.mkdir()
		(bin_folder / "git").write_text("#!/bin/sh\necho 'fatal: detected dubious ownership' >&2\nexit 128\n")
		(bin_folder / "git").chmod(0o755)
		os.environ["PATH"] = f"{bin_folder}{os.pathsep}{os.environ['PATH']}"
		check, checked = self.norm(project)
		self.assertEqual((check.status, check.label), ("KO", ALL_LABEL))
		self.assertEqual(checked, ["main.c", "test_main.c"])

	def test_a_project_the_repository_ignores_whole_is_checked_whole(self):
		project = self.project({"main.c": GOOD, "test_main.c": BAD}, inside="home")
		(self.folder / "home" / ".gitignore").write_text(f"{self.name}/\n")
		self.git(self.folder / "home", "init")
		check, checked = self.norm(project)
		self.assertEqual((check.status, check.label), ("KO", ALL_LABEL))
		self.assertEqual(checked, ["main.c", "test_main.c"])
