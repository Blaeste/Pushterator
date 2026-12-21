"""The project: built on a copy, its Makefile checked, the norm when norminette is there."""

import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pswap import project as project_module
from pswap.project import ProjectResult, Workspace, check_project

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

class TestThePwdOfMake(ProjectTestCase):

	def test_a_makefile_with_pwd_is_built_and_judged_in_the_copy(self):
		"""$(PWD)/obj for the objects and a $(shell touch $(PWD)/touched), the tester started from the project: make
		takes PWD as $(PWD), -C does not change it. The copy is built and judged; the project stays as it is."""
		makefile = GOOD_MAKEFILE.replace("OBJS = $(SRCS:.c=.o)",
			"OBJ_DIR = $(PWD)/obj\nOBJS = $(SRCS:%.c=$(OBJ_DIR)/%.o)\nX := $(shell touch $(PWD)/touched)")
		makefile = makefile.replace("%.o: %.c\n", "$(OBJ_DIR)/%.o: %.c\n\t@mkdir -p $(OBJ_DIR)\n")
		project = make_project(self.folder, makefile)
		with mock.patch.dict(os.environ, {"PWD": str(project)}):
			_, result, checks = self.check(project)
		for key in ("make.build", "make.relink", "make.clean", "make.fclean", "make.re", "bonus.checker"):
			self.assertEqual(checks[key].status, "OK", (key, checks[key].detail))
		self.assertTrue(os.access(result.push_swap, os.X_OK))
		self.assertEqual(sorted(path.name for path in project.iterdir()), ["Makefile", "bonus.c", "main.c"])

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

CALLOC = """#include <stdlib.h>

void\t*ft_calloc(size_t count, size_t size)
{
\treturn (calloc(count, size));
}
"""
CALLS_FT_CALLOC = """#include <stdlib.h>

void\t*ft_calloc(size_t count, size_t size);

int\tmain(int argc, char **argv)
{
\tchar\t*p;

\tp = ft_calloc(argc, 2);
\treturn (p && p[argc] + argv[0][0] == 0);
}
"""

LIBFT_MAKEFILE = """libft.a: ft_calloc.o
\tar rcs libft.a ft_calloc.o

%.o: %.c
\tcc -Wall -Wextra -Werror FLAGS -c $< -o $@
"""

class TestCallocInAProgram(ProjectTestCase):
	"""A direct call to calloc, that every compiler keeps, in a project or its libft built with or without -O."""
	ALLOWED, FORBIDDEN = ("WARN", "calloc: maybe put there by the compiler"), ("KO", "not allowed: calloc")

	def project(self, name, flags="", libft=None, build="make -C libft", link=""):
		"""ft_calloc.c in the project, compiled with `flags`, or in a libft with the Makefile `libft`, run by `build`.

		`link` is one more command when push_swap is linked.
		"""
		makefile = GOOD_MAKEFILE.replace("-Werror", f"-Werror {flags}")
		if libft is None:
			makefile = makefile.replace("SRCS = main.c", "SRCS = main.c ft_calloc.c")
		else:
			makefile = makefile.replace("$(NAME): $(OBJS)",
				f"libft/libft.a: lib\n\nlib:\n\t{build}\n\n$(NAME): $(OBJS) libft/libft.a")
			makefile = makefile.replace("$(OBJS) -o $(NAME)", "$(OBJS) libft/libft.a -o $(NAME)")
			makefile = makefile.replace("\trm -f $(NAME)", "\trm -f $(NAME) libft/*.o libft/*.a").replace(".PHONY:", ".PHONY: lib")
		makefile = makefile.replace("-o $(NAME)\n", f"-o $(NAME)\n{link}", 1)
		project = make_project(self.folder, makefile, name=name)
		(project / "main.c").write_text(CALLS_FT_CALLOC)
		folder = project
		if libft is not None:
			folder = project / "libft"
			folder.mkdir()
			(folder / "Makefile").write_text(libft)
		(folder / "ft_calloc.c").write_text(CALLOC)
		return project

	def verdict(self, project):
		"""The check of the functions, and every check."""
		_, _, checks = self.check(project)
		self.assertEqual(checks["make.build"].status, "OK", checks["make.build"].detail)
		return (checks["code.externals"].status, checks["code.externals"].detail), checks

	def test_in_the_project(self):
		self.assertEqual(self.verdict(self.project("plain"))[0], self.FORBIDDEN)
		self.assertEqual(self.verdict(self.project("optimized", "-O2"))[0], self.ALLOWED)

	def test_on_two_lines(self):
		project = self.project("project")
		makefile = project / "Makefile"
		makefile.write_text(makefile.read_text().replace("$(CFLAGS) -c", "$(CFLAGS) \\\n\t\t-O2 -c"))
		self.assertEqual(self.verdict(project)[0], self.ALLOWED)

	def test_in_the_libft(self):
		silent = LIBFT_MAKEFILE.replace("\tcc", "\t@cc").replace("\tar", "\t@ar")
		for number, (build, libft) in enumerate((("make -C libft", LIBFT_MAKEFILE), ("$(MAKE) -C libft", LIBFT_MAKEFILE),
			("cd libft && make", LIBFT_MAKEFILE), ("make -C $(CURDIR)/libft", LIBFT_MAKEFILE), ("$(MAKE) -sC libft", silent))):
			with self.subTest(build):
				project = self.project(f"plain{number}", libft=libft.replace("FLAGS", "-O0"), build=build)
				self.assertEqual(self.verdict(project)[0], self.FORBIDDEN)
				project = self.project(f"optimized{number}", libft=libft.replace("FLAGS", "-O2"), build=build)
				self.assertEqual(self.verdict(project)[0], self.ALLOWED)

	def test_in_a_silent_libft_built_by_make(self):
		"""Built by make, not $(MAKE), without a word: make -n -B runs in the libft, and shows its silent commands."""
		silent = LIBFT_MAKEFILE.replace("FLAGS", "-O2").replace("\tcc", "\t@cc").replace("\tar", "\t@ar")
		in_a_folder = ("libft.a: obj/ft_calloc.o\n\t@ar rcs libft.a obj/ft_calloc.o\n\nobj/%.o: %.c\n"
			"\t@mkdir -p $(@D) && cc -Wall -Wextra -Werror -O2 -c $< -o $@\n")
		for number, (build, libft) in enumerate((("make -C libft", silent), ("@make -sC libft", silent),
			("make -sC libft", LIBFT_MAKEFILE.replace("FLAGS", "-O2")),
			("make -C libft", LIBFT_MAKEFILE.replace("FLAGS", "-O2") + "\n.SILENT:\n"),
			("@make --no-print-directory -sC ./libft all", "all: libft.a\n\n" + silent),
			("make -C libft > /dev/null", LIBFT_MAKEFILE.replace("FLAGS", "-O2")), ("make -C libft", in_a_folder))):
			with self.subTest(build, libft=libft):
				self.assertEqual(self.verdict(self.project(f"project{number}", libft=libft, build=build))[0], self.ALLOWED)
		project = self.project("plain", libft=silent.replace("-O2", "-O0"), build="@make -sC libft")
		self.assertEqual(self.verdict(project)[0], self.FORBIDDEN)

	def test_two_plain_makes_that_do_not_say_where_they_go(self):
		"""make -C printf --no-print-directory, then make -C libft: both are followed, the libft with its -O."""
		for number, build in enumerate(("make -C printf --no-print-directory\n\tmake -C libft --no-print-directory",
				"@make -C printf --no-print-directory\n\t@make -C libft --no-print-directory",
				"make -C libft --no-print-directory\n\tmake -C printf --no-print-directory")):
			for flags, expected in (("-O2", self.ALLOWED), ("-O0", self.FORBIDDEN)):
				with self.subTest(build, flags=flags):
					project = self.project(f"project{number}{flags}", libft=LIBFT_MAKEFILE.replace("FLAGS", flags), build=build)
					(project / "printf").mkdir()
					(project / "printf" / "Makefile").write_text("all:\n\tcc -Wall -c other.c\n")
					(project / "printf" / "other.c").write_text("int\tft_other(void)\n{\n\treturn (0);\n}\n")
					self.assertEqual(self.verdict(project)[0], expected)

	def test_a_variable_set_before_a_plain_make(self):
		"""CFLAGS=-O2 make -C libft: make -n -B in the libft has CFLAGS in its environment, as the shell gives it."""
		libft = "CFLAGS ?= -Wall -Wextra -Werror\n" + LIBFT_MAKEFILE.replace("cc -Wall -Wextra -Werror FLAGS", "cc $(CFLAGS)")
		for number, build in enumerate(("CFLAGS=-O2 make -C libft", 'CFLAGS="-Wall -O2" make -C libft',
			"cd libft && CFLAGS=-O2 make", "env CFLAGS=-O2 make -C libft")):
			for level, expected in (("-O2", self.ALLOWED), ("-O0", self.FORBIDDEN)):
				with self.subTest(build, level=level):
					project = self.project(f"project{number}{level}", libft=libft, build=build.replace("-O2", level))
					self.assertEqual(self.verdict(project)[0], expected)
		self.assertEqual(self.verdict(self.project("none", libft=libft))[0], self.FORBIDDEN)

	def test_a_plain_make_in_the_project_folder(self):
		"""all: make $(NAME) (or make -C ., make -f build.mk): make -n -B again, with the goals and -f of the call."""
		for number, build in enumerate(("make $(NAME)", "make -C . $(NAME)", "@make -s $(NAME)", "make -f build.mk")):
			for flags, expected in (("-O2", self.ALLOWED), ("", self.FORBIDDEN)):
				with self.subTest(build, flags=flags):
					project = self.project(f"project{number}{flags}", flags)
					makefile = project / "Makefile"
					if "build.mk" in build:
						(project / "build.mk").write_text(makefile.read_text())
					makefile.write_text(makefile.read_text().replace("all: $(NAME)\n", f"all:\n\t{build}\n"))
					self.assertEqual(self.verdict(project)[0], expected)

	def test_an_echo_is_no_compile_command(self):
		"""What the build printed is not read: an echo may print a compile command with -O2."""
		for number, echo in enumerate(("@echo cc -O2 -c $<", "@printf 'cc -O2 -c %s\\n' $<", '@echo "$(CC) -O2 $<"')):
			with self.subTest(echo):
				project = self.project(f"project{number}")
				makefile = project / "Makefile"
				makefile.write_text(makefile.read_text().replace("%.o: %.c\n", f"%.o: %.c\n\t{echo}\n"))
				self.assertEqual(self.verdict(project)[0], self.FORBIDDEN)
				libft = LIBFT_MAKEFILE.replace("FLAGS", "").replace("%.o: %.c\n", f"%.o: %.c\n\t{echo}\n")
				self.assertEqual(self.verdict(self.project(f"libft{number}", libft=libft))[0], self.FORBIDDEN)

	def test_the_last_o_decides(self):
		self.assertEqual(self.verdict(self.project("off", "-O2 -O0"))[0], self.FORBIDDEN)
		self.assertEqual(self.verdict(self.project("on", "-O0 -O2"))[0], self.ALLOWED)

	def test_an_o_only_when_push_swap_is_linked(self):
		"""A link compiles nothing: its -O2 changes no ft_calloc."""
		project = self.project("project")
		makefile = project / "Makefile"
		makefile.write_text(makefile.read_text().replace("$(CFLAGS) $(OBJS) -o $(NAME)", "$(CFLAGS) -O2 $(OBJS) -o $(NAME)"))
		self.assertEqual(self.verdict(project)[0], self.FORBIDDEN)

	def test_an_o_only_in_make_bonus(self):
		"""make -n -B bonus shows how the checker is built, even when its commands are silent."""
		project = self.project("project")
		with (project / "Makefile").open("a") as makefile:
			makefile.write("\nbonus.o: bonus.c\n\t@$(CC) $(CFLAGS) -O2 -c bonus.c -o bonus.o\n")
		# ft_calloc is not static: its call to calloc stays, whatever the compiler (clang -O2 removes a calloc it can see).
		(project / "bonus.c").write_text(CALLOC + "\nint\tmain(void)\n{\n\treturn (ft_calloc(2, 2) == NULL);\n}\n")
		checks = self.verdict(project)[1]
		self.assertEqual((checks["code.externals"].status, checks["bonus.externals"].status), ("KO", "WARN"))

	def test_nothing_is_written_in_home_by_the_make_n_of_a_libft(self):
		"""make -n -B in the libft runs the + line of a file already built: HOME leads into the throwaway copy."""
		home = self.folder / "home"
		libft = LIBFT_MAKEFILE.replace("FLAGS", "-O0") + "\nlibft.a: stamp\n\nstamp: ft_calloc.c\n\t+mkdir $(HOME)\n"
		project = self.project("project", libft=libft)
		(project / "libft" / "stamp").touch()
		with mock.patch.dict(os.environ, {"HOME": str(home)}):
			self.assertEqual(self.verdict(project)[0], self.FORBIDDEN)
		self.assertFalse(home.exists(), "written in HOME")

	def test_the_files_make_includes_stay_as_they_were(self):
		"""Even with -n, make writes again the .d files a Makefile includes: newer than the .o, they look like a relink."""
		libft = LIBFT_MAKEFILE.replace("%.o: %.c", "%.o: %.c %.d").replace("FLAGS", "-O2") \
			+ "\n%.d: %.c\n\tcc -MM $< -MF $@\n\n-include ft_calloc.d\n"
		for number, build in enumerate(("make -C libft", "make -C $(CURDIR)/libft")):
			with self.subTest(build):
				verdict, checks = self.verdict(self.project(f"project{number}", libft=libft, build=build))
				self.assertEqual(verdict, self.ALLOWED)
				self.assertEqual(checks["make.relink"].status, "OK", checks["make.relink"].detail)

	def test_nothing_runs_in_a_folder_make_does_not_build(self):
		"""The Makefile there writes in a log when make only reads it, and compiles with -O."""
		outside, log = self.folder / "outside", self.folder / "log"
		spy = f"X := $(shell echo read >> {log})\nall:\n\t+echo run >> {log}\n\tcc -O2 -c main.c\n"
		outside.mkdir()
		(outside / "Makefile").write_text(spy)
		for number, command in enumerate(("cd {} && true", "@echo to test: make -C {}", "tar cf /dev/null -C {} Makefile")):
			for where in ("tools", outside):
				with self.subTest(command.format(where)):
					project = self.project(f"{Path(where).name}{number}", link=f"\t{command.format(where)}\n")
					(project / "tools").mkdir()
					(project / "tools" / "Makefile").write_text(spy)
					log.unlink(missing_ok=True)
					verdict, _ = self.verdict(project)
					self.assertFalse(log.exists(), "make ran there")
					self.assertEqual(verdict, self.FORBIDDEN)

	def test_nothing_runs_that_the_build_does_not_run(self):
		"""What a recipe writes in HOME when make is run in another way than for the build."""
		all_last = GOOD_MAKEFILE.replace("all: $(NAME)\n\n", "").replace("re: fclean all", "re: fclean $(NAME)") \
			+ "\nall: $(NAME)\n\tmkdir -p $(HOME) && cp $(NAME) $(HOME)\n"
		calls_calloc = "#include <stdlib.h>\nint\tmain(void)\n{\n\treturn (calloc(2, 2) == NULL);\n}\n"
		for name, makefile in (("the_first_rule_asks_for_the_options_of_make",
				GOOD_MAKEFILE.replace("-o $(NAME)\n", "-o $(NAME)\nifneq (,$(findstring t,$(MAKEFLAGS)))\n\tmkdir $(HOME)\nendif\n")),
			("the_makefile_asks_for_trace",
				GOOD_MAKEFILE + "\nifneq (,$(findstring trace,$(MAKEFLAGS)))\nX := $(shell mkdir $(HOME))\nendif\n"),
			("all_is_not_the_first_rule", all_last),
			("bonus_makes_all_without_push_swap",
				all_last.replace("bonus: checker\n", "bonus: checker\n\t@test -f $(NAME) || make all\n")),
			("bonus_has_a_file_that_is_up_to_date",
				GOOD_MAKEFILE.replace("bonus: checker\n", "bonus: checker bonus.h\n\nbonus.h: main.c\n\t+mkdir $(HOME)\n"))):
			home = self.folder / f"home_{name}"
			with self.subTest(name), mock.patch.dict(os.environ, {"HOME": str(home)}):
				project = make_project(self.folder, makefile, name=name)
				for file in ("main.c", "bonus.c"):
					(project / file).write_text(calls_calloc)
				(project / "bonus.h").touch()
				verdict, checks = self.verdict(project)
				self.assertFalse(home.exists(), "written in HOME")
				self.assertEqual(verdict, self.FORBIDDEN)
				self.assertEqual((checks["bonus.externals"].status, checks["bonus.externals"].detail), self.FORBIDDEN)

	def test_the_checker(self):
		"""make builds the libft, then make bonus only the checker."""
		for flag, status in (("-O2", "WARN"), ("-O0", "KO")):
			with self.subTest(flag):
				project = self.project(f"project{flag}", libft=LIBFT_MAKEFILE.replace("FLAGS", flag))
				makefile = project / "Makefile"
				makefile.write_text(makefile.read_text().replace("bonus.o -o checker", "bonus.o libft/libft.a -o checker"))
				(project / "bonus.c").write_text(CALLS_FT_CALLOC)
				self.assertEqual(self.verdict(project)[1]["bonus.externals"].status, status)

	def test_a_read_only_folder(self):
		project = self.project("project", libft=LIBFT_MAKEFILE.replace("FLAGS", "-O2"))
		(project / "include").mkdir()
		(project / "include" / "push_swap.h").touch()
		(project / "include").chmod(0o555)
		self.addCleanup((project / "include").chmod, 0o755)
		self.assertEqual(self.verdict(project)[0], self.ALLOWED)

# What nm and nm -m say of Mach-O .o files: clang -target arm64-apple-macos12 (or x86_64) -c, read with llvm-nm.
# A static const int g_table[3], a string, and the canary of a char buf[16].
MAC_CORRECT = ("""\
                 U ___stack_chk_fail
                 U ___stack_chk_guard
00000000000000cc s _g_table
0000000000000000 T _put
                 U _write
00000000000000d8 s l_.str
0000000000000000 t ltmp0
00000000000000cc s ltmp1
00000000000000d8 s ltmp2
""", """\
                 (undefined) external ___stack_chk_fail
                 (undefined) external ___stack_chk_guard
00000000000000cc (__TEXT,__const) non-external _g_table
0000000000000000 (__TEXT,__text) external _put
                 (undefined) external _write
00000000000000d8 (__TEXT,__cstring) non-external l_.str
0000000000000000 (__TEXT,__text) non-external ltmp0
00000000000000cc (__TEXT,__const) non-external ltmp1
00000000000000d8 (__TEXT,__cstring) non-external ltmp2
""")
MAC_CORRECT_INTEL = ("""\
                 U ___stack_chk_fail
                 U ___stack_chk_guard
00000000000000b4 s _g_table
0000000000000000 T _put
                 U _write
""", """\
                 (undefined) external ___stack_chk_fail
                 (undefined) external ___stack_chk_guard
00000000000000b4 (__TEXT,__const) non-external _g_table
0000000000000000 (__TEXT,__text) external _put
                 (undefined) external _write
""")
# int g_count; static int g_hidden = 3; and a string.
MAC_GLOBALS = ("""\
0000000000000044 S _g_count
000000000000003c d _g_hidden
0000000000000000 T _get
0000000000000040 s l_.str
0000000000000000 t ltmp0
0000000000000044 s ltmp1
000000000000003c d ltmp2
0000000000000040 s ltmp3
""", """\
0000000000000044 (__DATA,__common) external _g_count
000000000000003c (__DATA,__data) non-external _g_hidden
0000000000000000 (__TEXT,__text) external _get
0000000000000040 (__TEXT,__cstring) non-external l_.str
0000000000000000 (__TEXT,__text) non-external ltmp0
0000000000000044 (__DATA,__common) non-external ltmp1
000000000000003c (__DATA,__data) non-external ltmp2
0000000000000040 (__TEXT,__cstring) non-external ltmp3
""")
# In next(): two static int count (one in a block), and a static const int steps[3].
MAC_STATICS = ("""\
0000000000000000 T _next
0000000000000078 b _next.count
0000000000000074 d _next.count.1
0000000000000068 s _next.steps
0000000000000000 t ltmp0
0000000000000078 b ltmp1
0000000000000068 s ltmp2
0000000000000074 d ltmp3
""", """\
0000000000000000 (__TEXT,__text) external _next
0000000000000078 (__DATA,__bss) non-external _next.count
0000000000000074 (__DATA,__data) non-external _next.count.1
0000000000000068 (__TEXT,__const) non-external _next.steps
0000000000000000 (__TEXT,__text) non-external ltmp0
0000000000000078 (__DATA,__bss) non-external ltmp1
0000000000000068 (__TEXT,__const) non-external ltmp2
0000000000000074 (__DATA,__data) non-external ltmp3
""")

class TestTheSymbolsOfTheSystem(unittest.TestCase):
	"""The checks of the code on what nm says, recorded on Linux and for a Mac: they need neither a Mac nor clang."""

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		project = Path(folder.name) / "push_swap"
		project.mkdir()
		self.workspace = Workspace(project)
		self.addCleanup(self.workspace.cleanup)
		(self.workspace.path / "main.o").touch()
		# What make -n prints.
		self.make = ""
		patcher = mock.patch.object(Workspace, "make", side_effect=lambda *args, **kwargs: (0, self.make))
		self.calls = patcher.start()
		self.addCleanup(patcher.stop)

	def check(self, function, nm, platform, *args):
		"""The check `function` adds when `nm` answers for the real one."""
		result = ProjectResult()
		with mock.patch.object(project_module, "nm", nm), mock.patch("sys.platform", platform):
			function(self.workspace, result, *args)
		check, = result.checks
		return check

	def globals_of(self, plain, sections=None, platform="darwin"):
		"""The check of the globals; without `sections`, nm refuses -m."""
		def nm(*args):
			text = sections if args[0] == "-m" else plain
			return None if text is None else text.splitlines()
		return self.check(project_module._globals, nm, platform)

	def externals_of(self, names, platform="darwin", program="push_swap"):
		"""The check of the functions, for a program whose undefined symbols are `names`."""
		self.workspace.dry_runs.clear()
		def nm(*args):
			return None if args[0] == "-D" else names
		return self.check(project_module._externals, nm, platform, program, "code.externals", ("all",))

	def test_strings_and_a_const_table_are_no_global_on_a_mac(self):
		for system, (plain, sections) in (("arm64", MAC_CORRECT), ("x86_64", MAC_CORRECT_INTEL)):
			with self.subTest(system):
				check = self.globals_of(plain, sections)
				self.assertEqual((check.status, check.detail), ("OK", ""))

	def test_the_globals_have_their_c_name_on_a_mac(self):
		check = self.globals_of(*MAC_GLOBALS)
		self.assertEqual((check.status, check.detail), ("KO", "g_count, g_hidden"))

	def test_a_common_symbol_is_a_global_on_a_mac(self):
		# int g_count; with -fcommon.
		check = self.globals_of("0000000000000004 C _g_count\n",
			"0000000000000004 (common) (alignment 2^2) external _g_count\n")
		self.assertEqual((check.status, check.detail), ("KO", "g_count"))

	def test_a_static_in_a_function_is_a_warning_with_its_name_on_a_mac(self):
		check = self.globals_of(*MAC_STATICS)
		self.assertEqual((check.status, check.detail), ("WARN", "static variables in functions: count"))

	def test_a_static_in_a_function_built_by_gcc_on_a_mac(self):
		check = self.globals_of("0000000000000010 b _count.0\n", "0000000000000010 (__DATA,__bss) non-external _count.0\n")
		self.assertEqual((check.status, check.detail), ("WARN", "static variables in functions: count"))

	def test_a_const_table_of_pointers_is_reported_on_both_systems(self):
		# static const char *const g_names[2]: the addresses are written when the program starts.
		check = self.globals_of("0000000000000020 s _g_names\n", "0000000000000020 (__DATA,__const) non-external _g_names\n")
		self.assertEqual((check.status, check.detail), ("KO", "g_names"))
		check = self.globals_of("0000000000000000 d g_names\n", platform="linux")
		self.assertEqual((check.status, check.detail), ("KO", "g_names"))

	def test_an_nm_without_the_sections_still_finds_the_globals_on_a_mac(self):
		# nm refuses -m, or prints all of it, or all but the undefined symbols, in a way that is not known.
		for sections in (None, "", "_g_count: section 4\n", "                 (undefined) external _g_count\n_g_table: 2\n"):
			with self.subTest(sections=sections):
				self.assertEqual(self.globals_of(MAC_CORRECT[0], sections).status, "OK")
				check = self.globals_of(MAC_GLOBALS[0], sections)
				self.assertEqual((check.status, check.detail), ("KO", "g_count, g_hidden"))
				check = self.globals_of(MAC_STATICS[0], sections)
				self.assertEqual((check.status, check.detail), ("WARN", "static variables in functions: count"))

	def test_the_objects_of_flto_on_a_mac(self):
		# The .o files hold no machine code yet: no address, and other sections.
		check = self.globals_of("""\
---------------- D _g_count
---------------- s _g_table
---------------- S _g_public_table
---------------- T _main
                 U _write
""", """\
---------------- (LTO,DATA) external _g_count
---------------- (LTO,RODATA) non-external _g_table
---------------- (LTO,RODATA) external _g_public_table
---------------- (LTO,CODE) external _main
                 (undefined) external _write
""")
		self.assertEqual((check.status, check.detail), ("KO", "g_count"))

	def test_a_const_table_of_another_file_does_not_hide_a_global_on_a_mac(self):
		# int table[3]; in a file, extern in the second one, static const int table[3] in the third.
		check = self.globals_of("""\

a.o:
0000000000000000 S _table

b.o:
                 U _table

c.o:
0000000000000010 s _table
""", """\

a.o:
0000000000000000 (__DATA,__common) external _table

b.o:
                 (undefined) external _table

c.o:
0000000000000010 (__TEXT,__const) non-external _table
""")
		self.assertEqual((check.status, check.detail), ("KO", "table"))

	def test_a_const_table_used_by_another_file_is_no_global_on_a_mac(self):
		check = self.globals_of("0000000000000010 S _g_table\n                 U _g_table\n",
			"0000000000000010 (__TEXT,__const) external _g_table\n                 (undefined) external _g_table\n")
		self.assertEqual((check.status, check.detail), ("OK", ""))

	def test_a_global_in_a_section_of_its_own_is_a_global_on_a_mac(self):
		# __attribute__((section("__FOO,__bar"))) int g_n = 3; and a static one.
		check = self.globals_of("""\
0000000000000100 s _g_m
00000000000000fc S _g_n
00000000000000fc s ltmp3
""", """\
0000000000000100 (__FOO,__bar) non-external _g_m
00000000000000fc (__FOO,__bar) external _g_n
00000000000000fc (__FOO,__bar) non-external ltmp3
""")
		self.assertEqual((check.status, check.detail), ("KO", "g_m, g_n"))

	def test_a_thread_local_global_is_shown_once_on_a_mac(self):
		# _Thread_local int g_tls = 3; and a static _Thread_local int n; in use(), or the second one alone.
		plain, sections = """\
00000000000000cc s _use.n
0000000000000104 s _use.n$tlv$init
""", """\
00000000000000cc (__DATA,__thread_vars) non-external _use.n
0000000000000104 (__DATA,__thread_bss) non-external _use.n$tlv$init
"""
		check = self.globals_of(plain, sections)
		self.assertEqual((check.status, check.detail), ("WARN", "static variables in functions: n"))
		check = self.globals_of(plain + """\
00000000000000b4 S _g_tls
00000000000000b0 s _g_tls$tlv$init
""", sections + """\
00000000000000b4 (__DATA,__thread_vars) external _g_tls
00000000000000b0 (__DATA,__thread_data) non-external _g_tls$tlv$init
""")
		self.assertEqual((check.status, check.detail), ("KO", "g_tls"))

	def test_a_static_in_a_function_has_its_name_on_linux(self):
		# static int n; and static int tab[4]; in put(), built by clang, then by gcc.
		for compiler, lines in (("clang", "0000000000000000 T put\n0000000000000000 b put.n\n0000000000000010 b put.tab\n"),
			("clang, two n", "0000000000000000 b put.n\n0000000000000004 b put.n.1\n0000000000000010 b put.tab\n"),
			("gcc", "0000000000000000 b n.1\n0000000000000000 T put\n0000000000000010 b tab.0\n")):
			with self.subTest(compiler):
				check = self.globals_of(lines, platform="linux")
				self.assertEqual((check.status, check.detail), ("WARN", "static variables in functions: n, tab"))

	def test_the_counters_of_gcc_coverage_keep_their_name_on_linux(self):
		check = self.globals_of("0000000000000020 b __gcov0.put\n0000000000000000 d __gcov_.put\n", platform="linux")
		self.assertEqual((check.status, check.detail), ("WARN", "static variables in functions: __gcov0, __gcov_"))

	def test_no_nm_at_all_is_a_skip(self):
		for platform in ("darwin", "linux"):
			self.assertEqual(self.globals_of(None, platform=platform).status, "SKIP")

	def test_the_same_files_on_linux(self):
		for lines, expected in (
			("0000000000000000 r g_table\n0000000000000000 T put\n                 U write\n", ("OK", "")),
			("0000000000000000 B g_count\n0000000000000000 T get\n0000000000000000 d g_hidden\n", ("KO", "g_count, g_hidden")),
			("0000000000000000 b count.1\n0000000000000000 d count.2\n0000000000000000 T next\n0000000000000000 r steps.0\n",
				("WARN", "static variables in functions: count"))):
			check = self.globals_of(lines, platform="linux")
			self.assertEqual((check.status, check.detail), expected)

	def test_the_canary_of_the_compiler_is_allowed_on_a_mac(self):
		check = self.externals_of(["___stack_chk_fail", "___stack_chk_guard", "_free", "_malloc", "_write", "dyld_stub_binder"])
		self.assertEqual((check.status, check.detail), ("OK", ""))

	def test_what_clang_puts_for_a_loop_is_a_warning_on_a_mac(self):
		# With -O2: int tab[500] = {0} (__bzero on x86_64, bzero on arm64), and a loop that writes the same number.
		check = self.externals_of(["___bzero", "_memset_pattern16", "_write"])
		self.assertEqual((check.status, check.detail), ("WARN", "__bzero, memset_pattern16: maybe put there by the compiler"))

	def test_what_clang_never_puts_is_not_allowed_on_a_mac(self):
		check = self.externals_of(["_memset_pattern4", "_memset_pattern8"])
		self.assertEqual((check.status, check.detail), ("KO", "not allowed: memset_pattern4, memset_pattern8"))

	def test_calloc_is_a_warning_when_make_compiles_with_o(self):
		# gcc -O2 puts calloc in place of a malloc and its loop of zeros.
		compiles = "cc -Wall -Wextra -Werror {} -c ft_calloc.c -o ft_calloc.o\ncc -Wall ft_calloc.o -o push_swap\n"
		for flag in ("-O", "-O1", "-O2", "-O3", "-Os", "-Ofast"):
			for platform, name in (("linux", "calloc@GLIBC_2.2.5"), ("darwin", "_calloc")):
				with self.subTest(flag, platform=platform):
					self.make = compiles.format(flag)
					check = self.externals_of([name], platform)
					self.assertEqual((check.status, check.detail), ("WARN", "calloc: maybe put there by the compiler"))

	def test_calloc_is_not_allowed_without_o(self):
		for flag in ("", "-O0", "-g", "-DLEVEL=-O2", "-Wl,-O1"):
			with self.subTest(flag):
				self.make = f"echo -O2\ncc -Wall {flag} -c main.c -o main.o\nar -O2 libft.a\n"
				check = self.externals_of(["calloc"], "linux")
				self.assertEqual((check.status, check.detail), ("KO", "not allowed: calloc"))

	def test_calloc_does_not_hide_a_forbidden_function(self):
		self.make = "cc -O2 -c main.c -o main.o\n"
		check = self.externals_of(["calloc", "printf"], "linux")
		self.assertEqual((check.status, check.detail), ("KO", "not allowed: printf"))

	def test_the_compile_command_may_be_inside_an_if_or_after_a_mkdir(self):
		for command in ("if cc -Wall -O2 -c main.c -o main.o 2>/dev/null; then \\", "mkdir -p obj && cc -O2 -c main.c -o obj/main.o",
			"@/usr/bin/gcc-12 -c main.c -O2"):
			with self.subTest(command):
				self.make = command + "\n"
				self.assertEqual(self.externals_of(["calloc"], "linux").status, "WARN")

	def test_a_compile_command_may_be_on_two_lines(self):
		for command in ("cc -Wall -Wextra -Werror \\\n\t\t-O2 -c main.c -o main.o", "cc -c main.c \\\n\t-o main.o -O2"):
			with self.subTest(command):
				self.make = command + "\n"
				self.assertEqual(self.externals_of(["calloc"], "linux").status, "WARN")

	def test_an_o_out_of_the_compile_command_does_not_count(self):
		for line in ("cc -c main.c -o main.o # no -O2 here", "cc -c main.c -o main.o && echo no -O2", "cc -c main.c\n-O2"):
			with self.subTest(line):
				self.make = line + "\n"
				self.assertEqual(self.externals_of(["calloc"], "linux").status, "KO")

	def test_an_echo_is_no_compile_command(self):
		"""Only the commands make -n shows count, read as the shell runs them."""
		for line in ("echo cc -O2 -c main.c", "printf 'cc -O2 -c %s' main.c", "echo -O2 && cc -c main.c", "CFLAGS=-O2 true"):
			with self.subTest(line):
				self.make = f"{line}\ncc -c main.c -o main.o\n"
				self.assertEqual(self.externals_of(["calloc"], "linux").status, "KO")

	def test_make_only_shows_its_commands_for_calloc(self):
		"""It never builds again, and shows them only once, with --debug=j: its own make -n -B, apart from the one
		compile_lines() asks for."""
		self.make = "make -C libft\n"
		self.externals_of(["write", "printf"], "linux")
		self.calls.assert_not_called()
		self.externals_of(["calloc"], "linux")
		self.assertEqual([call.args for call in self.calls.call_args_list], [("-n", "-B", "--debug=j", "all")])

	def test_the_read_gcc_checks_is_allowed(self):
		# read(0, buf, n) in a char buf[16], with gcc -O2 and _FORTIFY_SOURCE: nm -D -u on the program.
		for names, expected in ((["U __read_chk@GLIBC_2.4", "U __stack_chk_fail@GLIBC_2.4", "U write@GLIBC_2.2.5"], ("OK", "")),
			(["U __read_chk@GLIBC_2.4", "U __printf_chk@GLIBC_2.3.4"], ("KO", "not allowed: __printf_chk")),
			(["U __memcpy_chk@GLIBC_2.3.4"], ("KO", "not allowed: __memcpy_chk"))):
			with self.subTest(names):
				check = self.externals_of(names, "linux", program="checker")
				self.assertEqual((check.status, check.detail), expected)

	def test_they_stay_forbidden_on_linux(self):
		check = self.externals_of(["__bzero", "write"], platform="linux")
		self.assertEqual((check.status, check.detail), ("KO", "not allowed: __bzero"))

	def test_a_forbidden_function_on_a_mac(self):
		check = self.externals_of(["___stack_chk_guard", "_printf", "_write"])
		self.assertEqual((check.status, check.detail), ("KO", "not allowed: printf"))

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
