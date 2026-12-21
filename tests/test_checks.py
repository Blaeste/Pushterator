"""Kit file, renamed for each tester: change it where KIT.sha256 says the kit comes from, then run tools/sync_kit.py.

The checks of the kit on the Makefile: the second make builds nothing, and reading what make would do changes
nothing in the copy.
"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pswap import checks, run

# FLAGS: more flags; DEPENDS: what a .o depends on, after its .c; FIRST: what comes first, for all and for program.
MAKEFILE = """CFLAGS = -Wall -Wextra -Werror FLAGS
OBJS = main.o

all: FIRST program

program: FIRST $(OBJS)
	cc $(CFLAGS) $(OBJS) -o $@

%.o: %.c DEPENDS
	cc $(CFLAGS) -c $< -o $@

clean:
	rm -f $(OBJS) $(OBJS:.o=.d)

fclean: clean
	rm -f program

re: fclean all

.PHONY: all clean fclean re

"""
INCLUDE = "-include $(OBJS:.o=.d)\n"
DEPENDENCIES = "%.d: %.c\n\tcc -MM $< -o $@\n\n" + INCLUDE

def snapshot(folder):
	"""Each path under `folder` with its kind, rights, date and what a file holds (never through a named pipe)."""
	found = {}
	for path in sorted(Path(folder).rglob("*")):
		info = path.lstat()
		found[path.relative_to(folder).as_posix()] = (info.st_mode, info.st_mtime_ns,
			path.read_bytes() if path.is_file() and not path.is_symlink() else None)
	return found

class TestTheMakefile(unittest.TestCase):

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.project = Path(folder.name) / "project"
		self.project.mkdir()
		(self.project / "main.c").write_text("int\tmain(void)\n{\n\treturn (0);\n}\n")

	def workspace(self, extra="", flags="", depends="", first=("", "")):
		"""A workspace with the project built; `extra` is the end of its Makefile."""
		makefile = MAKEFILE.replace("FLAGS\n", f"{flags}\n", 1).replace("DEPENDS", depends)
		for name in first:
			makefile = makefile.replace("FIRST", name, 1)
		(self.project / "Makefile").write_text(makefile + extra)
		workspace = checks.Workspace(self.project)
		self.addCleanup(workspace.cleanup)
		status, output = workspace.make()
		self.assertEqual(status, 0, output)
		return workspace

	def files(self, workspace):
		"""Each file of the copy, and of the folder around it, with its date and what it holds."""
		return {path.relative_to(workspace.root).as_posix(): (path.lstat().st_mtime_ns, path.is_file() and path.read_bytes())
			for path in workspace.root.rglob("*")}

	def relink(self, workspace):
		"""The status of each check of the Makefile, as a tester asks them."""
		result = checks.ProjectResult()
		checks.compile_lines(workspace, result, "Makefile")
		checks.relink(workspace, result, "Makefile", "program")
		return {check.key: check.status for check in result.checks}

	def test_no_relink_with_dependency_files(self):
		for name, options in (("none", {}), ("-MMD", {"extra": INCLUDE, "flags": "-MMD -MP"}),
			("a rule", {"extra": DEPENDENCIES}),
			("a rule, and the .o depends on the .d", {"extra": DEPENDENCIES, "depends": "%.d"})):
			with self.subTest(name):
				self.assertEqual(self.relink(self.workspace(**options)),
					{"make.cc": "OK", "make.flags": "OK", "make.relink": "OK"})

	def test_a_relink_is_still_found(self):
		for name, options in (("the program", {"extra": "program: force\nforce:\n"}),
			("the .o", {"extra": "main.o: force\nforce:\n"}),
			("with a .d", {"extra": DEPENDENCIES + "main.o: force\nforce:\n", "depends": "%.d"})):
			with self.subTest(name):
				self.assertEqual(self.relink(self.workspace(**options))["make.relink"], "KO")

	def test_a_library_built_by_a_rule_of_another_name(self):
		"""No rule says how to make libft.a: what make would do can be read only where it is already built."""
		(self.project / "libft").mkdir()
		(self.project / "libft" / "Makefile").write_text("libft.a:\n\techo > libft.a\n")
		workspace = self.workspace("library:\n\tmake -C libft\n", first=("library", "libft/libft.a"))
		self.assertEqual(self.relink(workspace), {"make.cc": "OK", "make.flags": "OK", "make.relink": "OK"})

	def test_a_dry_run_changes_nothing_in_the_copy(self):
		"""Even with -n, make writes the .d again, and runs $(shell) and the lines with a +."""
		workspace = self.workspace("X := $(shell date +%N > shell.txt)\nplus:\n\t+date +%N > plus.txt\nall: plus\n" + DEPENDENCIES,
			depends="%.d")
		before = self.files(workspace)
		self.assertIn("project/plus.txt", before)
		status, output = workspace.dry_run("all")
		self.assertEqual(status, 0)
		self.assertIn("-c main.c -o main.o", output)
		self.assertEqual(self.files(workspace), before)

	def test_a_dry_run_is_asked_once(self):
		workspace = self.workspace()
		with mock.patch.object(checks.Workspace, "make", return_value=(0, "cc")) as make:
			self.assertEqual([workspace.dry_run("all"), workspace.dry_run("all"), workspace.dry_run("-C", "libft")], [(0, "cc")] * 3)
		self.assertEqual([call.args for call in make.call_args_list], [("-n", "-B", "all"), ("-n", "-B", "-C", "libft")])

	def test_the_scratch_copy_is_always_removed(self):
		workspace = self.workspace()
		before = self.files(workspace)
		project = {name: file for name, file in before.items() if name.startswith("project")}
		with workspace.scratch() as scratch:
			self.assertEqual(self.files(scratch), project)
			self.assertEqual(scratch.make("re")[0], 0)
		self.assertEqual(self.files(workspace), before)
		for error in (KeyboardInterrupt, ValueError):
			with self.assertRaises(error), mock.patch.object(checks.Workspace, "make", side_effect=error):
				workspace.dry_run("all")
			self.assertEqual(self.files(workspace), before)
			with self.assertRaises(error), mock.patch("shutil.copystat", side_effect=error):
				workspace.dry_run("all")
			self.assertEqual(self.files(workspace), before)

	def read_only(self, folder):
		"""A folder with a file inside, where nothing can be written, made as it was when the test ends."""
		folder.mkdir()
		(folder / "file").write_text("a")
		folder.chmod(0o555)
		self.addCleanup(folder.chmod, 0o755)

	def test_read_only_folders_are_removed_too(self):
		"""One of the project, with another inside, and one that make leaves so."""
		self.read_only(self.project / "docs")
		(self.project / "docs").chmod(0o755)
		self.read_only(self.project / "docs" / "inside")
		(self.project / "docs").chmod(0o555)
		workspace = self.workspace("cache:\n\tmkdir cache && touch cache/file && chmod 555 cache\n", first=("cache", ""))
		before = self.files(workspace)
		with workspace.scratch() as scratch:
			self.assertEqual([oct((scratch.path / name).stat().st_mode & 0o777) for name in ("docs", "docs/inside", "cache")],
				["0o555"] * 3)
			self.assertTrue((scratch.path / "cache" / "file").is_file())
		self.assertEqual(self.files(workspace), before)
		self.assertEqual(self.relink(workspace), {"make.cc": "OK", "make.flags": "OK", "make.relink": "OK"})
		workspace.cleanup()
		self.assertFalse(workspace.root.exists())

	def test_a_link_out_of_the_project_is_left_out_of_the_copy(self):
		"""make would write in a folder of the student: git pushes the link, not what it points to."""
		outside = self.project.parent / "outside"
		outside.mkdir()
		(outside / "Makefile").write_text("all:\n\ttouch built\n")
		(self.project / "libft").symlink_to(outside)
		(self.project / "near").symlink_to(Path("..") / "outside")
		(self.project / "far").symlink_to(Path(*[".."] * len(self.project.parts)) / outside.relative_to("/"))
		(self.project / "header.h").symlink_to(outside / "Makefile")
		before = snapshot(outside)
		workspace = self.workspace("links:\n\t-make -C libft\n\t-make -C far\n\t-touch near/x header.h\n", first=("links", ""))
		self.assertEqual(sorted(path.name for path in workspace.path.iterdir()), ["Makefile", "header.h", "main.c", "main.o",
			"program"])
		self.assertFalse((workspace.path / "header.h").is_symlink())
		self.assertEqual(self.relink(workspace), {"make.cc": "OK", "make.flags": "OK", "make.relink": "OK"})
		workspace.cleanup()
		self.assertEqual(snapshot(outside), before)

	def test_a_link_inside_the_project_leads_inside_the_copy(self):
		"""Even one written with the whole path of the project, that would lead to the student's folder."""
		(self.project / "srcs").mkdir()
		(self.project / "srcs" / "x.h").write_text("")
		(self.project / "whole").symlink_to(self.project.resolve() / "srcs")
		(self.project / "short").symlink_to("srcs")
		(self.project / "srcs" / "back").symlink_to(self.project.resolve())
		workspace = self.workspace("links:\n\ttouch whole/made\n", first=("links", ""))
		self.assertFalse((self.project / "srcs" / "made").exists())
		with workspace.scratch() as scratch:
			for copy in (workspace, scratch):
				self.assertEqual([(copy.path / name).resolve() for name in ("whole", "short", "srcs/back/srcs")],
					[(copy.path / "srcs").resolve()] * 3)
				self.assertTrue((copy.path / "whole" / "made").is_file())

	def test_what_a_link_points_to_is_never_changed(self):
		"""It may be a real folder of the student, read-only or not; a link make leaves to it is not in a scratch copy."""
		outside = self.project.parent / "outside"
		self.read_only(outside)
		workspace = self.workspace(f"cache:\n\tmkdir cache && ln -s {outside.resolve()} cache/link && chmod 555 cache\n",
			first=("cache", ""))
		with workspace.scratch() as scratch:
			self.assertEqual(sorted(path.name for path in (scratch.path / "cache").iterdir()), [])
		workspace.cleanup()
		self.assertFalse(workspace.root.exists())
		self.assertEqual(oct(outside.stat().st_mode & 0o777), "0o555")
		self.assertEqual((outside / "file").read_text(), "a")

	def unreadable(self):
		"""What make may leave in the copy that cannot be read: (name, command). Nothing is forbidden to root."""
		leaves = [("pipe", "mkfifo pipe")]
		if os.geteuid() != 0:
			leaves += [("secret", "touch secret && chmod 000 secret"), ("closed", "mkdir closed && chmod 000 closed"),
				# Listed but not entered (chmod -R 644 .): what it holds cannot be seen, by make either.
				("listed", "mkdir listed && touch listed/file && chmod 644 listed")]
		return leaves

	def test_a_scratch_copy_holds_a_stand_in_for_what_cannot_be_read(self):
		"""With the same rights and date: make -n asks only whether it is there and how old it is. Without it, make
		would stop there, before the commands that come after."""
		for name, leaves in self.unreadable():
			for flags, status in (("-Wall -Wextra -Werror", "OK"), ("", "KO")):
				with self.subTest(name, flags=flags):
					workspace = self.workspace(f"{name}:\n\t{leaves}\nlast.o: main.c\n\tcc {flags} -c main.c -o last.o\n",
						first=(name, f"{name} last.o"))
					made = (workspace.path / name).lstat()
					with workspace.scratch() as scratch:
						stand_in = (scratch.path / name).lstat()
						self.assertEqual((stand_in.st_mode, stand_in.st_mtime_ns), (made.st_mode, made.st_mtime_ns))
					self.assertEqual(self.relink(workspace), {"make.cc": "OK", "make.flags": status, "make.relink": "OK"})
					self.assertEqual([path.name for path in workspace.root.iterdir()], ["project"])
					workspace.cleanup()
					self.assertFalse(workspace.root.exists())

	def test_no_relink_with_dependency_files_and_what_cannot_be_read(self):
		"""make -n never runs in the copy itself, where it would write the .d files again."""
		for name, leaves in self.unreadable():
			with self.subTest(name):
				workspace = self.workspace(f"{name}:\n\t{leaves}\n" + DEPENDENCIES, depends="%.d", first=(name, ""))
				self.assertEqual(self.relink(workspace), {"make.cc": "OK", "make.flags": "OK", "make.relink": "OK"})

	def test_what_make_prints_is_capped_like_a_run_of_the_suites(self):
		workspace = self.workspace("loud:\n\t@yes | head -c 5000000\n")
		status, output = workspace.make("loud")
		self.assertNotEqual(status, 0)
		self.assertLess(len(output), run.MAX_OUTPUT + (1 << 20))
		self.assertTrue(output.endswith(run.too_long_text(run.MAX_OUTPUT)), output[-200:])

	def test_make_is_read_in_the_copy_itself_when_there_is_no_room_for_another(self):
		workspace = self.workspace()
		with mock.patch("shutil.copy2", side_effect=OSError("No space left on device")):
			self.assertEqual(self.relink(workspace), {"make.cc": "OK", "make.flags": "OK", "make.relink": "OK"})

	def test_a_dry_run_names_the_folders_of_the_copy(self):
		"""Not those of the scratch copy, that is no longer there."""
		workspace = self.workspace("library:\n\t@echo $(CURDIR)/libft\n")
		status, output = workspace.dry_run("library")
		self.assertEqual(status, 0)
		self.assertIn(f"echo {workspace.path.resolve()}/libft\n", output)
		self.assertNotIn(f"{os.sep}scratch-", output)

class TestTheCopy(unittest.TestCase):

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.project = Path(folder.name) / "project"
		self.project.mkdir()
		(self.project / "Makefile").write_text("all:\n")
		made = []

		def mkdtemp(*args, **kwargs):
			made.append(Path(real(*args, **kwargs)))
			return str(made[-1])

		real = tempfile.mkdtemp
		patcher = mock.patch("tempfile.mkdtemp", side_effect=mkdtemp)
		patcher.start()
		self.addCleanup(patcher.stop)
		self.made = made

	def closed(self, path, folder=False):
		"""A file (or a folder) nobody may read, made as it was when the test ends."""
		if folder:
			path.mkdir()
			(path / "file.c").write_text("")
		else:
			path.write_text("")
		path.chmod(0o000)
		self.addCleanup(path.chmod, 0o700)

	def test_a_file_that_cannot_be_read_stops_the_copy(self):
		"""Each one is said, with why; nothing is left in the temporary folder."""
		os.mkfifo(self.project / "pipe")
		(self.project / "srcs").mkdir()
		expected = [("pipe", "a named pipe")]
		if os.geteuid() != 0:
			self.closed(self.project / "secret.c")
			self.closed(self.project / "srcs" / "closed", folder=True)
			expected += [("secret.c", "Permission denied"), ("srcs/closed", "Permission denied")]
		with self.assertRaises(checks.CopyError) as raised:
			checks.Workspace(self.project)
		self.assertEqual(sorted(raised.exception.files), expected)
		self.assertEqual([path.exists() for path in self.made], [False])

	def test_a_folder_that_can_be_listed_but_not_entered(self):
		"""chmod 644 or 600 on a folder, what chmod -R 644 . does: each file in it is said; nothing is left."""
		if os.geteuid() == 0:
			self.skipTest("root enters every folder")
		srcs = self.project / "srcs"
		srcs.mkdir()
		(srcs / "a.c").write_text("")
		self.addCleanup(srcs.chmod, 0o700)
		for mode in (0o644, 0o600):
			with self.subTest(oct(mode)):
				srcs.chmod(mode)
				with self.assertRaises(checks.CopyError) as raised:
					checks.Workspace(self.project)
				self.assertEqual(raised.exception.files, [("srcs/a.c", "Permission denied")])
				self.assertFalse(any(path.exists() for path in self.made))

	def test_what_is_not_copied_may_be_unreadable(self):
		"""What make builds, .git, and what a link out of the project leads to."""
		os.mkfifo(self.project / "main.o")
		(self.project / ".git").mkdir()
		os.mkfifo(self.project / ".git" / "pipe")
		outside = self.project.parent / "outside"
		outside.mkdir()
		os.mkfifo(outside / "pipe")
		(self.project / "libft").symlink_to(outside)
		workspace = checks.Workspace(self.project)
		self.addCleanup(workspace.cleanup)
		self.assertEqual(sorted(path.name for path in workspace.path.iterdir()), ["Makefile"])

	def test_the_error_names_the_files_and_says_what_to_do(self):
		self.assertEqual(checks.copy_error([("secret.c", "Permission denied")]), ("Unreadable file in the project: secret.c",
			"secret.c: Permission denied\nThe tests cannot run: make these files readable (chmod u+r) or remove them, then run again."))
		files = [(f"f{number}.c", "Permission denied") for number in range(12)]
		title, detail = checks.copy_error(files)
		self.assertEqual(title, "12 unreadable files in the project: f0.c, f1.c, f2.c, …")
		self.assertEqual(detail.splitlines()[9:], ["f9.c: Permission denied", "…",
			"The tests cannot run: make these files readable (chmod u+r) or remove them, then run again."])

class TestThePwdOfMake(unittest.TestCase):
	"""make takes PWD from the environment as $(PWD), and -C does not change it: each make of the tester has the
	folder of the copy where the student would stand, never the folder the tester was started from."""

	MAKEFILE = ("OBJ_DIR = $(PWD)/obj\nX := $(shell touch $(PWD)/touched)\nall: $(OBJ_DIR)/a.o\n"
		"$(OBJ_DIR)/a.o: a.c\n\t@mkdir -p $(OBJ_DIR)\n\tcc -c a.c -o $@\n")

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.project = Path(folder.name) / "project"
		self.project.mkdir()
		(self.project / "Makefile").write_text(self.MAKEFILE)
		(self.project / "a.c").write_text("int\ta(void)\n{\n\treturn (0);\n}\n")
		# Started from the student's project: the usual case.
		patcher = mock.patch.dict(os.environ, {"PWD": str(self.project)})
		patcher.start()
		self.addCleanup(patcher.stop)

	def workspace(self):
		workspace = checks.Workspace(self.project)
		self.addCleanup(workspace.cleanup)
		return workspace

	def files(self, folder):
		return sorted(str(path.relative_to(folder)) for path in folder.rglob("*"))

	def test_the_build_and_make_n_stay_in_the_copy(self):
		workspace = self.workspace()
		status, output = workspace.make()
		self.assertEqual(status, 0, output)
		self.assertEqual(self.files(workspace.path), ["Makefile", "a.c", "obj", "obj/a.o", "touched"])
		_, output = workspace.dry_run("all")
		self.assertIn(f"cc -c a.c -o {workspace.path}/obj/a.o", output)
		self.assertEqual(self.files(self.project), ["Makefile", "a.c"])

	def test_where_the_shell_of_a_plain_make_stands(self):
		"""make -C libft: PWD is the root of the copy, as for a real make -C; cd libft && make: libft."""
		(self.project / "libft").mkdir()
		(self.project / "libft" / "Makefile").write_text("X := $(shell touch $(PWD)/touched)\nall:\n\t@echo pwd=$(PWD)\n")
		(self.project / "Makefile").write_text("all:\n\tmake -C libft\n\tcd libft && make\n")
		workspace = self.workspace()
		self.assertFalse(checks.optimized(workspace, "all"))
		self.assertEqual([workspace.dry_runs[run][1].count(f"pwd={folder}\n") for run, folder in (
			(("-C", "libft"), workspace.path), ((("-C", "libft"), (), "libft"), workspace.path / "libft"))], [1, 1])
		self.assertEqual(self.files(self.project), ["Makefile", "a.c", "libft", "libft/Makefile"])

class TestTheShellCommands(unittest.TestCase):
	"""What make -n prints, read as the shell runs it: (the folder of each command, its words)."""

	def test_each_command_of_a_line(self):
		self.assertEqual(checks.shell_commands("mkdir -p obj && cc -O2 -c a.c -o obj/a.o; echo ok | tee log || true\n"),
			[(".", ["mkdir", "-p", "obj"]), (".", ["cc", "-O2", "-c", "a.c", "-o", "obj/a.o"]), (".", ["echo", "ok"]),
			(".", ["tee", "log"]), (".", ["true"])])

	def test_a_line_cut_by_a_backslash_its_comment_and_its_redirections(self):
		self.assertEqual(checks.shell_commands("cc -Wall \\\n\t-O2 -c a#b.c 2>&1 >/dev/null # -O3 here\n# cc -O3 -c a.c\n"),
			[(".", ["cc", "-Wall", "-O2", "-c", "a#b.c"])])

	def test_cd_and_parentheses(self):
		self.assertEqual(checks.shell_commands("cd libft && make && cd ..; (cd mlx; make all) ; make -C x\n"
			"{ cd ./a/../b && make; }; make\n"),
			[("libft", ["make"]), ("mlx", ["make", "all"]), (".", ["make", "-C", "x"]), ("b", ["make"]), ("b", ["make"])])

	def test_if_while_and_for(self):
		self.assertEqual(checks.shell_commands("if cc -O2 -c a.c; then echo ok; else exit 1; fi\n"),
			[(".", ["cc", "-O2", "-c", "a.c"]), (".", ["echo", "ok"]), (".", ["exit", "1"])])
		self.assertEqual(checks.shell_commands("for d in libft mlx; do make -C $d; done; ! true\n"),
			[(".", ["make", "-C", "libft"]), (".", ["make", "-C", "mlx"]), (".", ["true"])])
		self.assertEqual(checks.shell_commands('for d in a b; do (cd "${d}" && make); done\n'),
			[("a", ["make"]), ("b", ["make"])])

	def test_operators_written_together(self):
		self.assertEqual(checks.shell_commands("(cd a&&make);(cd b||make)|cat>log&&cc -c x.c>/dev/null 2>&1\n"),
			[("a", ["make"]), ("b", ["make"]), (".", ["cat"]), (".", ["cc", "-c", "x.c"])])

	def test_the_variables_set_for_a_command(self):
		self.assertEqual(checks.shell_commands('CFLAGS="-Wall -O2" make -C libft; X=1 cd sub && Y= make; Z=1\n'),
			[(".", ["CFLAGS=-Wall -O2", "make", "-C", "libft"]), ("sub", ["Y=", "make"])])

	def test_what_only_the_shell_knows(self):
		self.assertEqual(checks.shell_commands("cd $(dirname x) && make; cd - && make; cd && make\n"),
			[(None, ["make"]), (None, ["make"]), (None, ["make"])])
		(folder, words), = checks.shell_commands("make -C $(dirname x) all\n")
		self.assertEqual((folder, words[:3]), (".", ["make", "-C", "$"]))
		self.assertEqual(checks.shell_commands("echo 'a quote left open\n"), [])
		# What changes the folder or the PWD as only the shell knows: PWD=x, export PWD, unset PWD, a script read.
		line = "PWD=/x; make; export X=1 PWD=/y && make; unset PWD; make; . ./a.sh; make\n"
		self.assertEqual(checks.shell_commands(line),
			[(None, ["make"]), (None, ["make"]), (None, ["make"]), (None, ["make"])])
		self.assertEqual(checks.shell_commands("export X=1; make\n"), [(".", ["export", "X=1"]), (".", ["make"])])

class TestTheOptimizedCompile(unittest.TestCase):
	"""A command that compiles C (-c, or a .c file) with a compiler as its command word; its last -O decides."""

	def test_compiled_with_o(self):
		for words in (["cc", "-O2", "-c", "a.c"], ["cc", "-O0", "-O3", "-c", "a.c"], ["gcc-12", "-O", "a.c", "-o", "a"],
			["/usr/bin/clang", "-c", "a.c", "-Os"], ["x86_64-linux-gnu-gcc", "-Ofast", "-c", "a.c"],
			["CCACHE=1", "env", "-u", "X", "CC=cc", "ccache", "cc", "-Oz", "-c", "a.c"], ["time", "-p", "cc", "-Og", "-c", "a.c"]):
			with self.subTest(words):
				self.assertTrue(checks.compiles_with_o(words))

	def test_not_compiled_with_o(self):
		for words in (["cc", "-c", "a.c"], ["cc", "-O2", "-O0", "-c", "a.c"], ["cc", "-O2", "a.o", "-o", "a"],
			["echo", "cc", "-O2", "-c", "a.c"], ["printf", "cc -O2 -c a.c"], ["CFLAGS=-O2", "make"],
			["cc", "-DLEVEL=-O2", "-Wl,-O1", "-c", "a.c"], ["cc", "-O2", "-MM", "a.c"], ["ar", "-O2", "rcs", "a.c"],
			["c++", "-O2", "-c", "a.c"], ["cc-wrapper.sh", "-O2", "-c", "a.c"]):
			with self.subTest(words):
				self.assertFalse(checks.compiles_with_o(words))

class TestWhatMakeCompilesWith(unittest.TestCase):
	"""optimized(): read in make -n only, then in each folder a plain make enters; nothing is built, nothing written."""

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.folder = Path(folder.name)
		self.project = self.folder / "project"
		self.project.mkdir()

	def optimized(self, makefile, files=None, goals=("all",)):
		"""optimized() on a project with this Makefile and these other files, and the arguments of each make -n."""
		(self.project / "Makefile").write_text(makefile)
		for name, text in (files or {}).items():
			(self.project / name).parent.mkdir(parents=True, exist_ok=True)
			(self.project / name).write_text(text)
		workspace = checks.Workspace(self.project)
		self.addCleanup(workspace.cleanup)
		return checks.optimized(workspace, *goals), list(workspace.dry_runs)

	def another(self):
		"""A new project folder, for the next case."""
		self.project = self.folder / f"case{len(list(self.folder.iterdir()))}"
		self.project.mkdir()

	def test_the_compile_commands_of_the_project(self):
		for recipe, expected in (("@cc -Wall -O2 -c main.c -o main.o", True), ("cc -O2 -O0 -c main.c", False),
			("@echo cc -O2 -c main.c\n\tcc -c main.c", False), ("@printf 'cc -O2 -c %s\\n' main.c; cc -c main.c", False),
			("cc -c main.c && echo -O2", False), ("cc -O2 main.o -o program", False), ("cc -c main.c # -O2", False)):
			with self.subTest(recipe):
				self.another()
				self.assertEqual(self.optimized(f"all:\n\t{recipe}\n"), (expected, [("all",)]))

	def test_a_folder_a_plain_make_enters(self):
		"""make -n does not show what a make that is not $(MAKE) would run: make -n -B runs there too."""
		library = "CFLAGS = -Wall FLAGS\nall: libft.a\nlibft.a: ft.o\n\t@ar rcs $@ $^\n%.o: %.c\n\t@cc $(CFLAGS) -c $< -o $@\n"
		for command, folder, extra, standing in (("make -C libft", "libft", (), "."),
			("@make -s -C libft > /dev/null 2>&1", "libft", (), "."), ("make --no-print-directory -sC ./libft all", "libft", ("all",), "."),
			("make --directory=libft", "libft", (), "."), ("cd libft && make && cd ..", "libft", (), "libft"),
			("for d in libft; do make -C $$d; done", "libft", (), "."), ('(cd "my libft"; make -s)', "my libft", (), "my libft"),
			("cd libs && make -C ft", "libs/ft", (), "libs")):
			for flags, expected in (("-O2", True), ("-O0", False)):
				with self.subTest(command, flags=flags):
					self.another()
					files = {f"{folder}/Makefile": library.replace("FLAGS", flags), f"{folder}/ft.c": ""}
					# Where its shell stands (PWD) is in the arguments of the make -n when it is not the root.
					run = ("-C", folder, *extra) if standing == "." else (("-C", folder, *extra), (), standing)
					self.assertEqual(self.optimized(f"all:\n\t{command}\n", files), (expected, [("all",), run]))

	def test_the_goals_variables_and_makefile_of_the_call(self):
		library = "CFLAGS = -Wall\nlibft.a:\n\tcc $(CFLAGS) -c ft.c\nfast: CFLAGS += -O2\nfast: libft.a\n"
		for command, files, args in (("make -C libft fast", {"libft/Makefile": library}, ("fast",)),
			('make -C libft CFLAGS="-Wall -O3"', {"libft/Makefile": library}, ("CFLAGS=-Wall -O3",)),
			("make -C libft -f Makefile.lib", {"libft/Makefile.lib": library.replace("-Wall\n", "-Wall -O2\n")},
				("-f", "Makefile.lib"))):
			with self.subTest(command):
				self.another()
				self.assertEqual(self.optimized(f"all:\n\t{command}\n", files), (True, [("all",), ("-C", "libft", *args)]))

	def test_folders_in_folders(self):
		files = {"libs/Makefile": "all:\n\t@make -s -C ft\n", "libs/ft/Makefile": "all:\n\t@cc -O2 -c ft.c\n"}
		# make runs "make -s -C ft" itself: ft keeps the PWD of the make of libs, the root (-C does not change it).
		self.assertEqual(self.optimized("all:\n\tmake -C libs\n", files),
			(True, [("all",), ("-C", "libs"), ("-C", "libs/ft")]))
		files["libs/Makefile"] = "all:\n\tmake -C ft\n"
		self.another()
		self.assertEqual(self.optimized("all:\n\tcd libs && $(MAKE)\n", files), (True, [("all",), (("-C", "libs/ft"), (), "libs")]))

	def test_the_variables_set_before_a_plain_make(self):
		"""CFLAGS=-O2 make -C libft: its make -n -B has them in its environment, as the shell gives them, and so do the
		plain makes it runs; a Makefile that sets the variable still wins, as in the build."""
		library = "CFLAGS ?= -Wall\nall:\n\t@cc $(CFLAGS) -c ft.c\n"
		for command, value, expected in (("CFLAGS=-O2 make -C libft", "-O2", True),
			('CFLAGS="-Wall -O3" make -C libft', "-Wall -O3", True), ("cd libft && CFLAGS=-O2 make", "-O2", True),
			("env CFLAGS=-O2 make -C libft", "-O2", True), ("for o in -O2; do CFLAGS=$$o make -C libft; done", "-O2", True),
			("CFLAGS=-O0 make -C libft", "-O0", False)):
			with self.subTest(command):
				self.another()
				runs = [("all",), (("-C", "libft"), (("CFLAGS", value),), "libft" if command.startswith("cd") else ".")]
				self.assertEqual(self.optimized(f"all:\n\t{command}\n", {"libft/Makefile": library}), (expected, runs))
		self.another()
		runs = [("all",), (("-C", "libft"), (("CFLAGS", "-O2"),), ".")]
		self.assertEqual(self.optimized("all:\n\tCFLAGS=-O2 make -C libft\n", {"libft/Makefile": library.replace("?=", "=")}),
			(False, runs))
		self.another()
		files = {"libs/Makefile": "all:\n\t@make -s -C ft\n", "libs/ft/Makefile": library}
		variables = (("CFLAGS", "-O2"), ("X", "1"))
		# What the plain make in libs gets of them only make knows (export, unexport): not followed, the KO T33 accepts.
		self.assertEqual(self.optimized("all:\n\tX=1 CFLAGS=-O2 make -C libs\n", files),
			(False, [("all",), (("-C", "libs"), variables, ".")]))
		self.another()
		makefile = "CFLAGS ?= -Wall\nall:\n\tCFLAGS=-O2 make prog\nprog:\n\t@cc $(CFLAGS) -c main.c\n"
		self.assertEqual(self.optimized(makefile), (True, [("all",), (("prog",), (("CFLAGS", "-O2"),), ".")]))

	def test_the_makefile_between_decides_what_a_plain_make_gets(self):
		"""CFLAGS=-O2 make -C libft, then a plain make -C sub in libft: sub gets what libft exports, its own CFLAGS or
		nothing (unexport), only make knows: sub is not followed."""
		sub = {"libft/sub/Makefile": "CFLAGS ?= -Wall\nall:\n\t@cc $(CFLAGS) -c x.c\n"}
		for libft in ("CFLAGS = -Wall -Wextra -Werror\n", "unexport CFLAGS\n", "CFLAGS ?= -Wall\n"):
			for name, text in (("?=", sub["libft/sub/Makefile"]), ("+=", sub["libft/sub/Makefile"].replace("?=", "+="))):
				with self.subTest(libft, sub=name):
					self.another()
					files = {"libft/Makefile": libft + "all:\n\tmake -C sub\n", "libft/sub/Makefile": text}
					self.assertEqual(self.optimized("all:\n\tCFLAGS=-O2 make -C libft\n", files),
						(False, [("all",), (("-C", "libft"), (("CFLAGS", "-O2"),), ".")]))

	def test_the_options_that_change_what_make_reads(self):
		"""-e (the environment over the Makefile), --eval, -I: kept in what the plain make is given."""
		library = {"libft/Makefile": "CFLAGS = -O2\n-include flags.mk\nall:\n\t@cc $(CFLAGS) -c ft.c\n",
			"libft/inc/flags.mk": "CFLAGS = -O0\n"}
		low = (("CFLAGS", "-O0"),)
		for command, job, expected in (("CFLAGS=-O0 make -e -C libft", (("-C", "libft", "-e"), low, "."), False),
			("CFLAGS=-O0 make --environment-overrides -C libft", (("-C", "libft", "-e"), low, "."), False),
			("CFLAGS=-O0 make -se -C libft", (("-C", "libft", "-e"), low, "."), False),
			("CFLAGS=-O0 make -C libft", (("-C", "libft"), low, "."), True),
			("CFLAGS=-O3 make -e -C libft", (("-C", "libft", "-e"), (("CFLAGS", "-O3"),), "."), True),
			("make --eval='override CFLAGS = -O0' -C libft", ("-C", "libft", "--eval=override CFLAGS = -O0"), False),
			("make -I inc -C libft", ("-C", "libft", "-I", "inc"), False), ("make -C libft", ("-C", "libft"), True)):
			with self.subTest(command):
				self.another()
				files = dict(library) if "-I" in command else {"libft/Makefile": library["libft/Makefile"]}
				self.assertEqual(self.optimized(f"all:\n\t{command}\n", files), (expected, [("all",), job]))

	def test_variables_before_make_the_tester_keeps_or_does_not_follow(self):
		"""HOME, TMPDIR and the language are the tester's for every make -n: such a make is followed without them. One
		that sets what changes make itself, the programs found or the shell, or a value only the shell knows: not
		followed, the KO stays."""
		files = {"libft/Makefile": "all:\n\t@cc -O2 -c ft.c\n"}
		for prefix in ("PATH=/usr/bin", "MAKEFLAGS=e", "MAKEFILES=x.mk", "GNUMAKEFLAGS=-e", "MFLAGS=-e", "LD_PRELOAD=x.so",
			"BASH_ENV=x", "CDPATH=/", "CFLAGS=$$EXTRA", "CFLAGS=$$(echo -O0)", "env -C libft", "PWD=x", "env PWD=x",
			"env -u PWD", "env -i", "env - PATH=/usr/bin"):
			with self.subTest(prefix):
				self.another()
				self.assertEqual(self.optimized(f"all:\n\t{prefix} make -C libft\n", files), (False, [("all",)]))
		for prefix in ("LANG=fr_FR.UTF-8", "LC_ALL=fr_FR.UTF-8 LANGUAGE=fr", "SHELL=/bin/bash"):
			with self.subTest(prefix):
				self.another()
				kept = (("SHELL", "/bin/bash"),) if "SHELL" in prefix else ()
				self.assertEqual(self.optimized(f"all:\n\t{prefix} make -C libft\n", files),
					(True, [("all",), (("-C", "libft"), kept, ".") if kept else ("-C", "libft")]))

	def test_a_variable_before_make_never_leads_out_of_the_copy(self):
		"""HOME=... TMPDIR=... make -C libft: its make -n still has the HOME and TMPDIR of the scratch copy."""
		home, temporary = self.folder / "home", self.folder / "tmp"
		home.mkdir()
		temporary.mkdir()
		writes = "X := $(shell touch $(HOME)/shell $$TMPDIR/shell)\nall:\n\t+touch ~/plus $(HOME)/plus $$TMPDIR/plus\n"
		files = {"libft/Makefile": writes + "\t@cc -O2 -c ft.c\n"}
		command = f"HOME={home} TMPDIR={temporary} make -C libft"
		self.assertEqual(self.optimized(f"all:\n\t{command}\n", files), (True, [("all",), ("-C", "libft")]))
		self.assertEqual([list(folder.iterdir()) for folder in (home, temporary)], [[], []])

	def test_the_options_as_make_reads_them(self):
		"""make 4.3: -O takes its value only glued (-Otarget), -E is --eval, a long option may be shortened to the start
		of only one; a make that stops on its options, or builds nothing (-n, -q, -t, --version), is not followed."""
		library = {"libft/Makefile": "CFLAGS = -O2\nall:\n\t@cc $(CFLAGS) -c ft.c\ntarget:\n\t@cc -c ft.c\n"}
		low, high, eval_ = (("CFLAGS", "-O0"),), (("CFLAGS", "-O2"),), "--eval=override CFLAGS = -O0"
		cases = [("CFLAGS=-O2 make -Otarget -C libft", "-Wall", (False, [(("-C", "libft"), high, ".")])),
			("CFLAGS=-O2 make -Orecurse -C libft", "-Wall", (False, [(("-C", "libft"), high, ".")])),
			("make -O target -C libft", "-O2", (False, [("-C", "libft", "target")])),
			("make -E 'override CFLAGS = -O0' -C libft", "-O2", (False, [("-C", "libft", eval_)])),
			("make -sE'override CFLAGS = -O0' -C libft", "-O2", (False, [("-C", "libft", eval_)])),
			("make --ev='override CFLAGS = -O0' -C libft", "-O2", (False, [("-C", "libft", eval_)]))]
		for option in ("--env", "--environment", "--environment-o"):
			cases.append((f"CFLAGS=-O0 make {option} -C libft", "-O2", (False, [(("-C", "libft", "-e"), low, ".")])))
		for command in ("make --direc=libft", "make --jobs 4 -C libft", "make -j 4 -C libft", "make -l 2.5 -C libft",
				"make -j -C libft", "make -kBw -C libft --debug", "make --no-print -C libft"):
			cases.append((command, "-O2", (True, [("-C", "libft")])))
		for command in ("CFLAGS=-O0 make --e -C libft", "make --q -C libft", "make -x -C libft",
				"make --silent=1 -C libft", "make --jobserver -C libft", "make -n -C libft", "make -q -C libft",
				"make -st -C libft",
				"make --dry -C libft", "make --version -C libft", "make -C libft -h", "make -C"):
			cases.append((command, "-O2", (False, [])))
		for command, flags, (expected, runs) in cases:
			with self.subTest(command):
				self.another()
				files = {"libft/Makefile": library["libft/Makefile"].replace("-O2", flags)}
				self.assertEqual(self.optimized(f"all:\n\t-{command}\n", files), (expected, [("all",), *runs]))

	def test_the_lines_make_runs_without_the_shell(self):
		"""make 4.3 runs a line itself unless it has a character of the shell out of single quotes, an = in its first
		word, or a word of the shell first."""
		for line in ("make -C sub", "make -s -C sub", "env X=1 make -C sub", "'make' -C sub", "make 'a;b'", "make P\\;",
				"make X=1", "time make", "echo make", "  make\t-C  sub  "):
			with self.subTest(line):
				self.assertTrue(checks.without_shell(line))
		for line in ("X=1 make -C sub", "make -C sub || true", "make > log", 'make -C "sub"', "cd sub && make",
				"exec make", "command make", "make -C $$X", "make 'open", "make -C sub; true", ". ./env", "test -d x",
				"make `x`",
				"make *", "make ~/x", "make !", "make {a}"):
			with self.subTest(line):
				self.assertFalse(checks.without_shell(line))

	def test_the_pwd_of_a_plain_make_in_a_folder_a_make_entered(self):
		"""make -C libft, then in libft a plain make: the one make runs itself keeps the PWD of the make of libft (the
		root), the one the shell runs gets the folder of the shell (libft, or after its cd). opt.mk, included from
		$(PWD), gives -O2: in the root, or in libft."""
		sub = "CFLAGS ?= -Wall\n-include $(PWD)/opt.mk\nall:\n\t@cc $(CFLAGS) -c x.c\n"
		for line, standing in (("make -C sub", "."), ("@make -s -C sub", "."), ("env X=1 make -C sub", "."),
				("'make' -C sub", "."), ("make -C sub || true", "libft"), ("X=1 make -C sub", "libft"),
				("make -C sub 2>/dev/null", "libft"), ("exec make -C sub", "libft"), ('make -C "sub"', "libft"),
				("cd sub && make", "libft/sub")):
			for where in (".", "libft"):
				with self.subTest(line, opt=where):
					self.another()
					files = {"libft/Makefile": f"all:\n\t{line}\n", "libft/sub/Makefile": sub,
						f"{where}/opt.mk": "CFLAGS = -O2\n"}
					optimized, runs = self.optimized("all:\n\tmake -C libft\n", files)
					pwd = runs[2][2] if len(runs[2]) == 3 else "."
					self.assertEqual((optimized, pwd), (where == standing, standing))

	def test_the_pwd_of_the_makes_a_make_runs(self):
		"""$(MAKE) -C libs, cd libs && $(MAKE), $(MAKE) -C libs || true: make -n runs them; the plain make -C ft they
		print gets the PWD of their make: the root, libs, the root (the shell of the line resets it)."""
		library = "CFLAGS ?= -Wall\n-include $(PWD)/opt.mk\nall:\n\t@cc $(CFLAGS) -c ft.c\n"
		for line, where, expected, job in (("$(MAKE) -C libs", ".", True, ("-C", "libs/ft")),
				("cd libs && $(MAKE)", "libs", True, (("-C", "libs/ft"), (), "libs")),
				("$(MAKE) -C libs || true", "libs", False, ("-C", "libs/ft"))):
			with self.subTest(line):
				self.another()
				files = {"libs/Makefile": "all:\n\tmake -C ft\n", "libs/ft/Makefile": library,
					f"{where}/opt.mk": "CFLAGS = -O2\n"}
				self.assertEqual(self.optimized(f"all:\n\t{line}\n", files), (expected, [("all",), job]))

	def test_what_a_make_passes_down_to_the_plain_makes_it_runs(self):
		"""In MAKEFLAGS: -e, -r, -R and --eval, given to them too. Variables (before it, VAR=value, in MAKEFLAGS) or -I:
		what they mean there only make knows (the Makefile between may change or unexport them): not followed."""
		sub = {"libft/Makefile": "all:\n\tmake -C sub\n",
			"libft/sub/Makefile": "CFLAGS ?= -O2\nall:\n\t@cc $(CFLAGS) -c x.c\n"}
		for command, runs in (("CFLAGS=-O0 make -C libft", [(("-C", "libft"), (("CFLAGS", "-O0"),), ".")]),
				("make -C libft CFLAGS=-O0", [("-C", "libft", "CFLAGS=-O0")]),
				("$(MAKE) -C libft CFLAGS=-O0", []), ("CFLAGS=-O0 $(MAKE) -C libft", []),
				("make -I inc -C libft", [("-C", "libft", "-I", "inc")]),
				("make --eval='override CFLAGS = -O0' -C libft",
					[("-C", "libft", "--eval=override CFLAGS = -O0"),
					("-C", "libft/sub", "--eval=override CFLAGS = -O0")])):
			with self.subTest(command):
				self.another()
				self.assertEqual(self.optimized(f"all:\n\t{command}\n", sub), (False, [("all",), *runs]))
		for command, runs, expected in (("make -r -C libft", [("-C", "libft", "-r"), ("-C", "libft/sub", "-r")], False),
				("make -e -C libft", [("-C", "libft", "-e"), ("-C", "libft/sub", "-e")], True),
				("make -C libft", [("-C", "libft"), ("-C", "libft/sub")], True)):
			with self.subTest(command):
				self.another()
				files = {**sub, "libft/sub/Makefile": "CFLAGS = -O2\nall: x.o\n", "libft/sub/x.c": ""}
				self.assertEqual(self.optimized(f"all:\n\t{command}\n", files), (expected, [("all",), *runs]))

	def test_where_only_make_knows_the_pwd_of_a_plain_make(self):
		"""SHELL, .SHELLFLAGS, .ONESHELL, IFS or PWD set in a file (the shell runs the line, or PWD is another): a plain
		make make would run itself in a folder its PWD is not is not followed, when something names PWD."""
		sub = "CFLAGS ?= -Wall\n-include $(PWD)/opt.mk\nall:\n\t@cc $(CFLAGS) -c x.c\n"
		for setting in ("SHELL = /bin/bash\n", "PWD := $(shell pwd)\n", ".SHELLFLAGS = -xc\n", "IFS = x\n",
				"unexport PWD\n", "all: SHELL = /bin/bash\n"):
			with self.subTest(setting):
				self.another()
				files = {"libft/Makefile": setting + "all:\n\tmake -C sub\n", "libft/sub/Makefile": sub,
					"opt.mk": "CFLAGS = -O2\n"}
				self.assertEqual(self.optimized("all:\n\tmake -C libft\n", files), (False, [("all",), ("-C", "libft")]))
		# In the root, its PWD is its folder: the shell or not, the same PWD.
		for setting in ("SHELL := /bin/bash\n", "PWD := $(shell pwd)\n"):
			with self.subTest(setting, folder="root"):
				self.another()
				files = {"libft/Makefile": sub.replace("x.c", "ft.c"), "opt.mk": "CFLAGS = -O2\n"}
				self.assertEqual(self.optimized(setting + "all:\n\tmake -C libft\n", files),
					(True, [("all",), ("-C", "libft")]))
		# Nothing names PWD: its PWD does not matter.
		self.another()
		files = {"libft/Makefile": "SHELL = /bin/bash\nall:\n\tmake -C sub\n",
			"libft/sub/Makefile": "all:\n\t@cc -O2 -c x.c\n"}
		self.assertEqual(self.optimized("all:\n\tmake -C libft\n", files),
			(True, [("all",), ("-C", "libft"), ("-C", "libft/sub")]))

	def test_a_pwd_only_the_shell_knows(self):
		"""PWD=x; export PWD=x; unset PWD; . ./env.sh; env -u PWD: the PWD of the make that follows only the shell
		knows: not followed."""
		library = {"libft/Makefile": "CFLAGS ?= -Wall\n-include $(PWD)/opt.mk\nall:\n\t@cc $(CFLAGS) -c ft.c\n",
			"opt.mk": "CFLAGS = -O2\n", "env.sh": "cd /\n"}
		for command in ("PWD=/x; make -C libft", "export PWD=/nowhere; make -C libft", "unset PWD; make -C libft",
				"readonly PWD=/x && make -C libft", ". ./env.sh && make -C libft", "env -u PWD make -C libft",
				"env -i make -C libft"):
			with self.subTest(command):
				self.another()
				self.assertEqual(self.optimized(f"all:\n\t{command}\n", library), (False, [("all",)]))
		self.another()
		self.assertEqual(self.optimized("all:\n\tmake -C libft\n", library), (True, [("all",), ("-C", "libft")]))

	def test_a_make_that_may_not_say_where_it_goes(self):
		"""--no-print-directory in the copy: a $(MAKE) may not say where it goes, the lines after it may be those of its
		make (from another folder): a plain make found after a make that said nothing is not followed."""
		files = {"libs/Makefile": "all:\n\tmake -C ft\n", "libs/ft/Makefile": "all:\n\t@cc -O0 -c ft.c\n",
			"ft/Makefile": "all:\n\t@cc -O2 -c ft.c\n"}
		for makefile, runs in (("all:\n\t$(MAKE) --no-print-directory -C libs\n", [("-C", "libs"), ("-C", "libs/ft")]),
				("MAKEFLAGS += --no-print-directory\nall:\n\t$(MAKE) -C libs\n", [("-C", "libs"), ("-C", "libs/ft")]),
				("all:\n\t$(MAKE) -C libs\n", [("-C", "libs/ft")])):
			with self.subTest(makefile):
				self.another()
				self.assertEqual(self.optimized(makefile, files), (False, [("all",), *runs]))
		# The first plain make is still followed.
		self.another()
		files = {"libft/Makefile": "all:\n\t@cc -O2 -c ft.c\n", "mlx/Makefile": "all:\n\t@cc -c mlx.c\n"}
		makefile = "MAKEFLAGS += --no-print-directory\nall:\n\tmake -C libft\n\tmake -C mlx\n"
		self.assertEqual(self.optimized(makefile, files), (True, [("all",), ("-C", "libft")]))

	def test_what_follows_two_dashes(self):
		"""make -C libft -- -e: after --, -e is a goal, not an option; it stays after -- in the make -n -B of libft."""
		files = {"libft/Makefile": "all:\n\t@cc -O2 -c ft.c\n-e:\n\t@cc -O0 -c ft.c\n"}
		self.assertEqual(self.optimized("all:\n\tmake -C libft -- -e\n", files),
			(False, [("all",), ("-C", "libft", "--", "-e")]))
		self.another()
		self.assertEqual(self.optimized("all:\n\tmake -C libft --\n", files), (True, [("all",), ("-C", "libft")]))

	def test_a_folder_make_n_entered_is_not_read_again(self):
		files = {"libft/Makefile": "all:\n\t@cc -O0 -c ft.c\n"}
		self.assertEqual(self.optimized("all:\n\t$(MAKE) -C libft\n\tmake -C libft\n\tmake all\n", files), (False, [("all",)]))

	def test_a_plain_make_in_the_project_folder(self):
		"""make $(NAME), make -C . $(NAME), make -f other.mk: make -n -B with the goals and -f of the call, as for a
		folder; never twice the same, so that make all in all ends."""
		rules = "NAME = prog\n$(NAME):\n\t@cc -Wall FLAGS -c main.c\n"
		for command, files, args in (("make $(NAME)", {}, ("prog",)), ("make -C . $(NAME)", {}, ("prog",)),
			("@make -s $(NAME) > /dev/null", {}, ("prog",)), ("make -f build.mk", {"build.mk": rules}, ("-f", "build.mk"))):
			for flags, expected in (("-O2", True), ("-O0", False)):
				with self.subTest(command, flags=flags):
					self.another()
					makefile = f"all:\n\t{command}\n" + ("" if files else rules.replace("FLAGS", flags))
					others = {name: text.replace("FLAGS", flags) for name, text in files.items()}
					self.assertEqual(self.optimized(makefile, others), (expected, [("all",), args]))
		for makefile, runs in (("all:\n\tmake all\n", [("all",)]), ("all:\n\tmake -C . all\n", [("all",)]),
			("all:\n\tmake\n", [("all",), ()]), ("all:\n\tmake re\nre:\n\tmake all\n", [("all",), ("re",)])):
			with self.subTest(makefile):
				self.another()
				self.assertEqual(self.optimized(makefile + "\tcc -c main.c\n"), (False, runs))

	def test_the_bonus(self):
		makefile = "all:\n\tcc -c main.c\nbonus:\n\t@cc -O2 -c bonus.c\n"
		self.assertEqual(self.optimized(makefile), (False, [("all",)]))
		self.another()
		self.assertEqual(self.optimized(makefile, goals=("all", "bonus")), (True, [("all",), ("bonus",)]))

	def test_nothing_runs_where_only_the_shell_knows_the_folder(self):
		files = {"libft/Makefile": "all:\n\tcc -O2 -c ft.c\n", "build.sh": "make -C libft\n"}
		for command in ("make -C $$(dirname libft/Makefile)", "cd `echo libft` && make", "sh build.sh",
			"cd $$HOME && make", "make -C libft/$(EMPTY)$$X"):
			with self.subTest(command):
				self.another()
				self.assertEqual(self.optimized(f"all:\n\t{command}\n", files), (False, [("all",)]))

	def test_never_a_folder_out_of_the_copy(self):
		outside = self.folder / "outside"
		outside.mkdir()
		(outside / "Makefile").write_text(f"X := $(shell touch {outside}/ran)\nall:\n\tcc -O2 -c a.c\n")
		(self.project / "inside").mkdir()
		(self.project / "inside" / "Makefile").write_text("all:\n\tcc -O2 -c a.c\n")
		(self.project / "link").symlink_to("inside")
		for command in (f"make -C {outside}", "make -C ../outside", "cd .. && make -C outside", "make -C missing"):
			with self.subTest(command):
				self.assertEqual(self.optimized(f"all:\n\t{command}\n"), (False, [("all",)]))
		self.assertEqual(sorted(path.name for path in outside.iterdir()), ["Makefile"])
		self.assertEqual(self.optimized("all:\n\tmake -C link\n"), (True, [("all",), ("-C", "inside")]))

	def test_make_n_writes_neither_in_home_nor_in_tmpdir(self):
		"""make -n runs $(shell) and the lines with a + (or $(MAKE)) of what it takes for out of date (-B)."""
		home, temporary = self.folder / "home", self.folder / "tmp"
		writes = "X := $(shell touch $(HOME)/shell $$TMPDIR/shell)\nall:\n\t+touch ~/plus $(HOME)/plus $$TMPDIR/plus\n"
		files = {"libft/Makefile": writes + "\tcc -c ft.c\n"}
		with mock.patch.dict(os.environ, {"HOME": str(home), "TMPDIR": str(temporary)}):
			self.assertEqual(self.optimized(writes + "\tmake -C libft\n", files), (False, [("all",), ("-C", "libft")]))
		self.assertEqual([path.exists() for path in (home, temporary)], [False, False])

	def test_it_stops_after_a_few_folders(self):
		files = {f"lib{number}/Makefile": "all:\n\tcc -c a.c\n" for number in range(12)}
		makefile = "all:\n" + "".join(f"\tmake -C lib{number}\n" for number in range(12))
		optimized, runs = self.optimized(makefile, files)
		self.assertEqual((optimized, len(runs)), (False, 1 + checks.MAX_FOLDERS))

if __name__ == "__main__":
	unittest.main()
