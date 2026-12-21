"""Kit file, the same in Pushterator, Linerator and Printerator: change it in Pushterator, then run tools/sync_kit.py.

The checks of a project that the testers share: the copy of the project
(Workspace), the checks found (ProjectResult, Check), the Makefile (its
compile commands, relink, clean, fclean and re), nm, the README the subject
asks for, and the norm. Each tester's project.py calls them, in its order,
between its own checks.

The project itself is never touched: everything happens in a copy, made
without what make builds, so that make starts from nothing. Nothing out of
the copy is written either: a link that leads out of the project is not
copied. Each check gives OK or KO; WARN (to look at) and SKIP (could not be
checked) are not counted.
"""

import copy
import os
import posixpath
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path

from . import NAME, tester
from .i18n import t
from .run import run_program, too_long_text

OK, KO, WARN, SKIP = "OK", "KO", "WARN", "SKIP"
FLAGS = ("-Wall", "-Wextra", "-Werror")
# A compiler at the start of a command (make -n), maybe with its path or version: cc, gcc-12, /usr/bin/clang.
COMPILER = re.compile(r"^\s*(?:@)?((?:\S*/)?(?:cc|gcc|clang|g\+\+|c\+\+)(?:-\d+(?:\.\d+)*)?)\s")

@dataclass
class Check:
	key: str
	group: str
	label: str
	status: str
	detail: str = ""

@dataclass
class ProjectResult:
	"""The checks found; on_check(check), when given, is called as each comes. A tester adds what it builds."""
	checks: list = field(default_factory=list)
	on_check: object = None

	def add(self, key, group, label, status, detail=""):
		check = Check(key, group, label, status, detail)
		self.checks.append(check)
		if self.on_check is not None:
			self.on_check(check)
		return check

	def status(self, key):
		return next((check.status for check in self.checks if check.key == key), None)

def tail(text, lines=12):
	return "\n".join(text.strip().splitlines()[-lines:])

def _built(source):
	"""What _copy must ignore to copy the project `source` without what make builds.

	Never copied: .git, the .o and .a files, what starts with the name of the
	tester, and at the root what make builds (tester.BUILT).
	"""
	source = source.resolve()

	def ignore(folder, names):
		skipped = {name for name in names if name == ".git" or name.endswith((".o", ".a"))
			or name.startswith(NAME)}
		if tester.BUILT and Path(folder).resolve() == source:
			skipped |= {name for name in names if name in tester.BUILT}
		return skipped

	return ignore

class CopyError(Exception):
	"""The project holds files the tester cannot read: files, [(path in the project, why)]."""

	def __init__(self, files):
		super().__init__(files)
		self.files = files

def copy_error(files):
	"""The title and the detail of the error of a project that holds `files` the tester cannot read (CopyError)."""
	names = [name for name, _ in files]
	if len(names) == 1:
		title = t("Unreadable file in the project: {file}", file=names[0])
	else:
		title = t("{count} unreadable files in the project: {files}", count=len(names),
			files=", ".join(names[:3]) + (", …" if len(names) > 3 else ""))
	lines = [t("{file}: {reason}", file=name, reason=reason) for name, reason in files[:10]]
	if len(files) > 10:
		lines.append("…")
	lines.append(t("The tests cannot run: make these files readable (chmod u+r) or remove them, then run again."))
	return title, "\n".join(lines)

def _why(mode):
	"""Why what is neither a folder, a link nor a regular file cannot be copied."""
	if stat.S_ISFIFO(mode):
		return t("a named pipe")
	return t("a socket") if stat.S_ISSOCK(mode) else t("a device")

def _copy(source, target, ignore=None, stand_ins=False):
	"""Copy the folder `source` to `target`, with the rights and the dates of all it holds; return what cannot be
	read in it, [(path in `source`, why)].

	A link stays a link when it leads inside `source`: then it leads to the
	same place inside `target`, even when it gives the whole path of
	`source`. One that leads out of `source` is left out, so that nothing
	done in `target` changes a folder of the student (at 42, git pushes the
	link and not what it points to). What cannot be read (a file or a folder
	nobody may read, a named pipe, a socket) is, with `stand_ins`, there
	empty, with the same rights and dates (a named pipe stays one): make -n
	only asks whether it is there and how old it is; what is in a folder
	that can be listed but not entered (chmod 644) is left out, as make
	cannot see it either. `ignore(folder, names)`
	as for shutil.copytree. OSError when something cannot be written in
	`target` (no room left).
	"""
	top = os.path.realpath(source)
	unreadable = []

	def name(path):
		relative = os.path.relpath(path, source)
		return str(source) if relative == "." else relative

	def walk(folder, into):
		os.mkdir(into)
		try:
			with os.scandir(folder) as found:
				entries = sorted(found, key=lambda entry: entry.name)
		except OSError as error:
			entries = []
			if not stand_ins:
				unreadable.append((name(folder), error.strerror or str(error)))
		skipped = ignore(folder, [entry.name for entry in entries]) if ignore else ()
		for entry in entries:
			if entry.name in skipped:
				continue
			path, copied = entry.path, os.path.join(into, entry.name)
			try:
				mode = entry.stat(follow_symlinks=False).st_mode
			except OSError as error:
				# In a folder that can be listed but not entered (chmod 644): make cannot see it either.
				if not stand_ins:
					unreadable.append((name(path), error.strerror or str(error)))
				continue
			if stat.S_ISLNK(mode):
				real = os.path.realpath(path)
				if real == top or real.startswith(top + os.sep):
					os.symlink(os.path.relpath(os.path.join(target, os.path.relpath(real, top)), into), copied)
					shutil.copystat(path, copied, follow_symlinks=False)
				continue
			if stat.S_ISDIR(mode):
				walk(path, copied)
				continue
			why = None if stat.S_ISREG(mode) else _why(mode)
			if why is None:
				try:
					shutil.copy2(path, copied)
					continue
				except PermissionError as error:
					why = error.strerror
			if not stand_ins:
				unreadable.append((name(path), why))
				continue
			if stat.S_ISFIFO(mode):
				os.mkfifo(copied)
			else:
				open(copied, "x").close()
			shutil.copystat(path, copied)
		shutil.copystat(folder, into)

	walk(source, target)
	return unreadable

def _remove(root):
	"""Remove the folder `root`, and the read-only folders in it, that rmtree alone leaves with their files.

	A link is removed, but what it points to is not touched: it may be a real
	folder of the student.
	"""
	for folder, names, _ in os.walk(root):
		for path in (os.path.join(folder, name) for name in names):
			# os.walk names the links to a folder too, and chmod would follow them.
			if not os.path.islink(path):
				with suppress(OSError):
					os.chmod(path, 0o700)
	shutil.rmtree(root, ignore_errors=True)

class Workspace:
	"""A copy of the project in a temporary folder, without what make builds; the tests may build there too.

	CopyError when the project holds what the tester cannot read: then
	nothing is left in the temporary folder.
	"""

	def __init__(self, source):
		self.source = Path(source).resolve()
		self.root = Path(tempfile.mkdtemp(prefix=f"{NAME}-"))
		self.path = self.root / (self.source.name or "project")
		# What dry_run() found, by arguments.
		self.dry_runs = {}
		try:
			unreadable = _copy(self.source, self.path, ignore=_built(self.source))
			if unreadable:
				raise CopyError(unreadable)
		except BaseException:
			self.cleanup()
			raise

	@contextmanager
	def scratch(self):
		"""A throwaway copy of the copy, a Workspace, then removed: the same files and dates.

		What make does there changes neither the files of the copy nor their
		dates. What make left in the copy that cannot be read is there empty
		(_copy). It is in the folder of this workspace: cleanup() would remove
		it too. OSError when it cannot be made: no room left.
		"""
		scratch = copy.copy(self)
		scratch.root = Path(tempfile.mkdtemp(prefix="scratch-", dir=self.root))
		scratch.path = scratch.root / self.path.name
		try:
			_copy(self.path, scratch.path, stand_ins=True)
			yield scratch
		finally:
			scratch.cleanup()

	# The program marked_make() made: "" before it is asked, None when there can be none.
	_marked = ""

	def marked_make(self):
		"""The path of a program that runs make as it is given, nothing more, and prints first
		"<path>: start <pid>\x1f<folder>\x1f<PWD>\x1f<MAKELEVEL>\x1f<MAKEFLAGS>", last "<path>: end <pid>"; None
		when there can be none (no make, a path with a space...).

		Given to make -n as MAKE in its environment, it is the $(MAKE) of every
		line (a Makefile that sets MAKE still wins): each make a $(MAKE) runs
		says where its lines start and end, and in which folder, with which
		PWD, MAKELEVEL and MAKEFLAGS it starts, whatever make printed meanwhile
		(optimized()). In the temporary folder, out of the copy, removed with
		it (cleanup()); made once.
		"""
		if self._marked == "":
			self._marked = None
			program, real = Path(tempfile.mkdtemp(prefix="make-", dir=self.root)) / "make", shutil.which("make")
			if real and sys.executable and all(PLAIN_PATH.fullmatch(path) for path in (str(program), sys.executable)):
				program.write_text(MARKED_MAKE.format(python=sys.executable, name=str(program), make=real))
				program.chmod(0o755)
				self._marked = str(program)
		return self._marked

	def dry_run(self, *args, environ=None, where=".", children=False):
		"""(exit code, the commands) of make -n -B with these arguments: what make would run to build all again.

		In a scratch copy: even with -n, make runs the commands of the files a
		Makefile includes (the .d), of $(shell) and of the lines with a + (or
		$(MAKE)), of a target already built too (-B). HOME and TMPDIR lead into
		the scratch copy, where they write. `environ`: more variables for
		make, as a VAR=value before a make gives them; never HOME nor TMPDIR.
		`where`: the folder of the copy the shell that runs make stands in
		(PWD, make()). The answer names the folders of this copy, as if make
		had run here, and is kept, for the checks that ask the same thing (by
		the arguments, and the variables and the folder when they are not the
		usual ones). When there can be no scratch copy, make runs here.
		children=True (optimized()): make -n -B --debug=j, with marked_make()
		as MAKE: make says where each line it runs ends, each $(MAKE) where
		its make starts and ends; what make printed on its errors comes after
		the line "<marked make>: errors". Its arguments start with --debug=j,
		so it is kept apart from the make -n -B of the other checks.
		"""
		environ = {name: value for name, value in (environ or {}).items() if name not in ("HOME", "TMPDIR")}
		marked, apart = {}, None
		if children:
			args = (JOBS, *args)
			marked = {"MAKE": self.marked_make()} if self.marked_make() else {}
			apart = f"{self.marked_make()}: errors" if self.marked_make() else None
		key = (args, tuple(sorted(environ.items())), where) if environ or where != "." else args
		if key not in self.dry_runs:
			try:
				with self.scratch() as scratch:
					home, temporary = scratch.root / "home", scratch.root / "tmp"
					home.mkdir()
					temporary.mkdir()
					status, output = scratch.make("-n", "-B", *args,
						environ={**environ, **marked, "HOME": str(home), "TMPDIR": str(temporary)}, where=where,
						apart=apart)
					# make says the real folder, when the temporary one is behind a link (on a Mac).
					output = output.replace(str(scratch.path.resolve()), str(self.path.resolve()))
					self.dry_runs[key] = status, output.replace(str(scratch.path), str(self.path))
			except OSError:
				self.dry_runs[key] = self.make("-n", "-B", *args, environ={**environ, **marked}, where=where,
					apart=apart)
		return self.dry_runs[key]

	def make(self, *args, timeout=300, environ=None, where=".", apart=None):
		"""Run make in the copy; return (exit code, what it printed: its output, then its errors). Its messages in
		English; `environ`: more variables. Past what a run of the suites may print (run.MAX_OUTPUT), it is stopped.

		make takes PWD from the environment as $(PWD), and -C does not change
		it: PWD is the folder of the copy where the student would stand when
		running this make (`where`, from the root of the copy: the root for
		the build), never the folder the tester was started from, that may be
		the student's project ($(PWD)/obj would be written there). Nor the
		MAKELEVEL of a make that would run the tester: this make is the one
		the student starts. `apart`: a line put between what it printed on
		its output and on its errors (read apart: optimized()).
		"""
		env = {**{name: value for name, value in os.environ.items() if name != "MAKELEVEL"}, "MAKEFLAGS": "",
			**(environ or {}), "LC_ALL": "C", "LANG": "C", "PWD": os.path.normpath(os.path.join(self.path, where))}
		done = run_program("make", ["-C", str(self.path), *args], timeout=timeout, text=True, env=env)
		if done.failed is not None:
			return 127, t("make cannot run: {error}", error=done.failed)
		if done.timed_out:
			return 124, t("make took more than {seconds} s", seconds=timeout)
		output = done.stdout + (f"\n{apart}\n" if apart else "") + done.stderr
		if done.too_long:
			return 1, f"{output}\n{too_long_text(done.too_long)}"
		return done.code, output

	def has(self, name):
		return (self.path / name).is_file()

	def program(self, name):
		"""The file `name` at the root of the copy, or None: executable, unless it is a library (.a)."""
		path = self.path / name
		if not path.is_file():
			return None
		return path if name.endswith(".a") or os.access(path, os.X_OK) else None

	def keep(self, name, as_name):
		"""A copy of the file `name` of the copy, kept apart (make fclean will not touch it), or None."""
		path = self.program(name)
		if path is None:
			return None
		kept = self.root / as_name
		shutil.copy(path, kept)
		return kept

	def objects(self):
		return sorted(path.relative_to(self.path).as_posix() for path in self.path.rglob("*.o"))

	def stamp(self, name):
		try:
			return (self.path / name).stat().st_mtime_ns
		except OSError:
			return None

	def cleanup(self):
		_remove(self.root)

def makefile(workspace):
	"""The Makefile without its comments, or None."""
	for name in ("Makefile", "makefile", "GNUmakefile"):
		path = workspace.path / name
		if path.is_file():
			lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
			return "\n".join(line.split("#", 1)[0] for line in lines)
	return None

def has_rule(code, rule):
	return re.search(rf"^(?:[^:=\n]*\s)?{rule}(?:\s[^:=\n]*)?\s*::?(?!=)", code, re.MULTILINE) is not None

def compile_lines(workspace, result, group):
	"""The compiler and its flags, read from the commands make would run; return those commands."""
	_, output = workspace.dry_run("all")
	lines = [line for line in output.splitlines() if COMPILER.match(line)]
	if not lines:
		reason = t("no compile command readable with make -n")
		result.add("make.cc", group, t("Compiled with cc"), SKIP, reason)
		result.add("make.flags", group, t("Flags -Wall -Wextra -Werror"), SKIP, reason)
		return lines
	compilers = sorted({os.path.basename(COMPILER.match(line).group(1)) for line in lines} - {"cc"})
	result.add("make.cc", group, t("Compiled with cc"), KO if compilers else OK,
		t("the subject asks for cc, the Makefile uses {compilers}", compilers=", ".join(compilers)) if compilers else "")
	compiles = [line for line in lines if " -c " in f" {line} "] or lines
	missing = sorted({flag for line in compiles for flag in FLAGS if flag not in line.split()}, key=FLAGS.index)
	result.add("make.flags", group, t("Flags -Wall -Wextra -Werror"), KO if missing else OK,
		t("missing: {flags}", flags=" ".join(missing)) if missing else "")
	return lines

def relink(workspace, result, group, target, archive=False):
	"""A second make builds nothing: `target` stays as it was, and no compile command runs (nor ar, for a library)."""
	before = workspace.stamp(target)
	_, output = workspace.make()
	relinked = workspace.stamp(target) != before or any(COMPILER.match(line)
		or (archive and re.match(r"^\s*@?ar\s", line)) for line in output.splitlines())
	result.add("make.relink", group, t("No relink"), KO if relinked else OK,
		t("a second make builds again although nothing changed") if relinked else "")

def clean(workspace, result, group, target):
	"""clean keeps `target` and removes the .o files, fclean removes them all, re builds `target` again."""
	problems = []
	if workspace.make("clean")[0] != 0:
		problems.append(t("make clean fails"))
	left = workspace.objects()
	if left:
		problems.append(t("{count} .o file(s) left, like {file}", count=len(left), file=left[0]))
	if workspace.program(target) is None:
		problems.append(t("clean must keep {name}", name=target))
	result.add("make.clean", group, t("clean removes the .o files and keeps {name}", name=target), KO if problems else OK,
		"\n".join(problems))
	problems = []
	if workspace.make("fclean")[0] != 0:
		problems.append(t("make fclean fails"))
	if workspace.stamp(target) is not None:
		problems.append(t("{name} still there", name=target))
	if workspace.objects():
		problems.append(t(".o files still there"))
	result.add("make.fclean", group, t("fclean removes {name} and the .o files", name=target), KO if problems else OK,
		"\n".join(problems))
	status, output = workspace.make("re")
	rebuilt = status == 0 and workspace.program(target) is not None
	result.add("make.re", group, t("re builds {name} again", name=target), OK if rebuilt else KO,
		"" if rebuilt else tail(output))
	if not rebuilt:
		workspace.make()

# What make -n shows, read as the shell runs it (shell_commands): what ends a command, and the words that open or
# close a block, skipped at the start of a command.
SEPARATORS = {";", "&&", "||", "|", "&", "|&", ";;"}
KEYWORDS = {"if", "then", "else", "elif", "fi", "while", "until", "do", "done", "!", "{", "}"}
# A redirection: >, >>, 2>&1 (read as 2, >&, 1), &>, <.
REDIRECTION = re.compile(r"[<>&]*[<>][<>&|]*")
# The operators of the shell, that shlex gives together when nothing is between them: ");" is ")" then ";".
OPERATORS = re.compile(r"&&|\|\||;;|\|&|>>|>&|&>|<<|>\||<&|[;|&()<>]")
# A variable set for a command (CC=cc make), and the programs that run the command that follows them.
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
WRAPPERS = {"env", "time", "command", "exec", "nice", "nohup", "ccache"}
# A compiler of C: cc, gcc, clang, with a version (gcc-12) or a target (x86_64-linux-gnu-gcc).
C_COMPILER = re.compile(r"(?:[\w.+-]+-)?(?:cc|gcc|clang)(?:-\d+(?:\.\d+)*)?")
# A level of optimization: -O, -O0 to -O3, -Os, -Og, -Oz, -Ofast.
LEVEL = re.compile(r"-O(?:\d+|s|g|z|fast)?")
# make -w (and -C) says where it goes, for its commands and those of each $(MAKE) it runs (make[1]: ...: one it runs).
ENTERING = re.compile(r"^\S*make(\[\d+\])?: (Entering|Leaving) directory [`'](.*)'$")
# What make itself says (make[1]: *** ..., make: Nothing to be done for 'all'.): not a command.
MESSAGE = re.compile(r"^\S*make(?:\[\d+\])?: ")
# make -n --debug=j (job.c, make 3.81 to 4.4) says when a line it runs ($(MAKE) and + lines, run even with -n) ends:
# "Reaping winning child <child> PID <n>" (losing: it failed), after all the line printed. Its "Putting child" and
# "Live child" come when make waits, after the fork: what the line prints may come before them, they say nothing.
# make -j adds the lines of its job tokens: the lines of children that run at once then mix.
JOBS = "--debug=j"
REAPED = re.compile(r"Reaping (?:winning|losing) child 0x[0-9a-fA-F]+ PID \d+(?: \(remote\)| ?)")
WAITING = re.compile(r"Putting child 0x[0-9a-fA-F]+ \(.*\) PID \d+(?: \(remote\))? on the chain\."
	r"|Live child 0x[0-9a-fA-F]+ \(.*\) PID \d+(?: \(remote\)| ?)"
	r"|Removing child 0x[0-9a-fA-F]+ PID \d+(?: \(remote\))? from chain\.")
TOKENS = re.compile(r"Need a job token\b|Obtained token for child\b|Released token for child\b|Jobserver client\b"
	r"|Got a SIGCHLD\b")
# A line of the children of make in a form REAPED and WAITING do not read (another make, a pipe before it).
CHILDREN = re.compile(r"(?:Putting|Live|Removing) child\b|Reaping (?:winning|losing) child\b")
# The program of Workspace.marked_make(): make as it is given, between two lines that say where it starts and ends.
MARKED_MAKE = """#!{python} -I
import os, signal, subprocess, sys
for number in (signal.SIGINT, signal.SIGTERM):
	signal.signal(number, signal.SIG_DFL)
sys.stdout.write("%s: start %d\\x1f%s\\x1f%s\\x1f%s\\x1f%s\\n" % ({name!r}, os.getpid(), os.getcwd(),
	os.environ.get("PWD", ""), os.environ.get("MAKELEVEL", ""), os.environ.get("MAKEFLAGS", "")))
sys.stdout.flush()
code = subprocess.call([{make!r}] + sys.argv[1:])
sys.stdout.write("%s: end %d\\n" % ({name!r}, os.getpid()))
sys.stdout.flush()
sys.exit(code if code >= 0 else 128 - code)
"""
# A path make and the kernel read as one word: in a line of make, after #!.
PLAIN_PATH = re.compile(r"[\w/.+-]+")
# The most make -n run after those of the goals asked, one for each plain make found.
MAX_FOLDERS = 8
# What a VAR=value before a plain make sets that its make -n is not given: the tester sets them for every make -n
# (the folders of the scratch copy, English messages), whatever the build has.
TESTER_SET = re.compile(r"HOME|TMPDIR|LANG|LANGUAGE|LC_\w+")
# What a VAR=value before a plain make may set that changes make itself (its options, its makefiles), the programs
# found and how they load, how the shell starts, or $(PWD): that make is not followed, its -O is not seen.
UNFOLLOWED = re.compile(r"PATH|CDPATH|IFS|ENV|BASH_ENV|PWD|LD_\w+|DYLD_\w+|(?:GNU)?MAKE\w*|MFLAGS")
# make 4.3 (job.c) runs a recipe line itself, without /bin/sh, unless the line has one of these characters out of
# single quotes, an = in its first word (VAR=value make) or one of these words first. A make it runs itself keeps the
# PWD of the make that runs it (-C does not change it); one the shell runs has the folder of the shell (dash, bash
# set PWD to it), after its cd.
SH_CHARS = set("#;\"*?[]&|<>(){}$`^~!")
SH_CMDS = {".", ":", "alias", "bg", "break", "case", "cd", "command", "continue", "eval", "exec", "exit", "export",
	"fc", "fg", "for", "getopts", "hash", "if", "jobs", "login", "logout", "read", "readonly", "return", "set", "shift",
	"test", "times", "trap", "type", "ulimit", "umask", "unalias", "unset", "wait", "while"}
# What sends every line to the shell (SHELL, .SHELLFLAGS, .ONESHELL, IFS), or gives the makes a make runs another PWD
# (PWD = ..., unexport PWD): when a file of the copy has one, only make knows the PWD of a make it runs itself.
SHELL_SETTINGS = re.compile(rb"(?:\bSHELL|\.SHELLFLAGS|\bIFS|\bPWD)\s*(?::{1,3}|[+?!])?=|\.ONESHELL\b"
	rb"|\b(?:define|undefine|unexport)\b[^\n]*(?:\bSHELL\b|\.SHELLFLAGS|\bIFS\b|\bPWD\b)")
# What the shell runs that changes its folder or its PWD as only it knows: what follows has no folder (None).
SHELL_MOVES = {".", "source", "eval", "pushd", "popd"}
SHELL_SETS = {"export", "unset", "readonly", "local", "declare", "typeset"}

def without_shell(line):
	"""Whether make runs the recipe line `line` (as make -n shows it) itself, without the shell, as job.c of make 4.3
	reads it with its own SHELL (/bin/sh): no character of SH_CHARS out of single quotes, no = in the first word, a
	first word not in SH_CMDS, no quote left open."""
	words, word, quoted, index, line = [], "", False, 0, line.strip(" \t")
	while index < len(line):
		char = line[index]
		if quoted:
			quoted = char != "'"
			word += char if quoted else ""
		elif char == "'":
			quoted = True
		elif char in SH_CHARS or (char == "=" and not words):
			return False
		elif char == "\\":
			index += 1
			word += line[index:index + 1]
		elif char in " \t":
			words.append(word)
			word = ""
			while line[index + 1:index + 2] in (" ", "\t"):
				index += 1
		else:
			word += char
		index += 1
	words.append(word)
	return not quoted and words[0] not in SH_CMDS

# What may change how make prints the lines of its children: -Orecurse (--output-sync=recurse) prints them after the
# Reaping line; --debug or -d (on MAKEFLAGS or a $(MAKE)), what it says of them.
MIXED = re.compile(rb"recurse\b|--deb|(?:MAKEFLAGS|\$[({]MAKE[)}])[^\n]*\s-[a-zA-Z]*d")

def _settings(root):
	"""(whether a file of the copy `root` names PWD, whether one has what SHELL_SETTINGS finds, whether one has what
	MIXED finds: the lines of the children of make may then not be where make -n shows them)."""
	found = [False, False, False]
	for folder, _, files in os.walk(root):
		for name in files:
			try:
				with open(os.path.join(folder, name), "rb") as stream:
					data = stream.read(1 << 20)
			except OSError:
				continue
			found = [found[0] or b"PWD" in data, found[1] or SHELL_SETTINGS.search(data) is not None,
				found[2] or MIXED.search(data) is not None]
	return tuple(found)

def _uncommented(line):
	"""The shell line without its comment: from a # that starts a word, out of quotes."""
	quote, escaped = None, False
	for index, char in enumerate(line):
		if escaped:
			escaped = False
		elif char == "\\" and quote != "'":
			escaped = True
		elif quote:
			quote = None if char == quote else quote
		elif char in "'\"":
			quote = char
		elif char == "#" and (index == 0 or line[index - 1] in " \t;&|()"):
			return line[:index]
	return line

def shell_commands(text):
	"""Each simple command of the shell lines `text` (what make -n prints): [(folder, words)].

	`folder` is where the command runs, from where its line starts ("."), after the cd before it and in its
	parentheses; None when only the shell knows it (cd $(...), cd -). The words are those of the shell (VAR=value
	before the command too), without quotes, redirections and the words that open a block (if, then, do...). A for
	loop gives its body once for each of its words. A line the shell could not read (a quote left open) gives nothing.
	"""
	found = []
	for line in text.replace("\\\n", " ").splitlines():
		lexer = shlex.shlex(_uncommented(line).lstrip(" \t@+-"), posix=True, punctuation_chars=True)
		lexer.whitespace_split, lexer.commenters = True, ""
		try:
			tokens = [part for token in lexer for part in (OPERATORS.findall(token)
				if not token.strip("();<>|&") else [token])]
		except ValueError:
			continue
		_commands(tokens, ".", found)
	return found

def _commands(tokens, folder, found):
	"""Add the simple commands of `tokens` (a shell line, read by shlex) to `found`, from `folder`."""
	words, saved, depth, index = [], [], 0, 0

	def end():
		nonlocal folder
		if words:
			folder = _command(words, folder, found)
			words.clear()

	while index < len(tokens):
		token = tokens[index]
		index += 1
		if depth:
			# Inside $( ): words of the command, that only the shell can read.
			depth += (token == "(") - (token == ")")
			words.append(token)
		elif token == "(" and words:
			depth = 1
			words.append(token)
		elif token == "(":
			saved.append(folder)
		elif token == ")":
			end()
			folder = saved.pop() if saved else folder
		elif token in SEPARATORS:
			end()
		elif REDIRECTION.fullmatch(token):
			if words and words[-1].isdigit():
				words.pop()
			index += 1
		elif token == "for" and not words:
			index = _loop(tokens, index, folder, found)
		elif token not in KEYWORDS or words:
			words.append(token)
	end()

def _loop(tokens, index, folder, found):
	"""for NAME in WORDS; do BODY; done, from tokens[index] (NAME): its body for each word; where it ends."""
	if index + 1 >= len(tokens) or tokens[index + 1] != "in":
		return index
	name, start = tokens[index], index + 2
	end = start
	while end < len(tokens) and tokens[end] not in SEPARATORS:
		end += 1
	if end + 1 >= len(tokens) or tokens[end + 1] != "do":
		return index
	body, depth, close = [], 1, end + 2
	while close < len(tokens):
		depth += (tokens[close] == "do") - (tokens[close] == "done")
		if depth == 0:
			break
		body.append(tokens[close])
		close += 1
	variable = re.compile(r"\$(?:\{" + re.escape(name) + r"\}|" + re.escape(name) + r"(?!\w))")
	for value in tokens[start:end]:
		_commands([variable.sub(lambda match: value, token) for token in body], folder, found)
	return close + 1

def _command(words, folder, found):
	"""Add the simple command `words` run from `folder` to `found`, with the VAR=value before it; return where the
	next one runs (after a cd)."""
	start = 0
	while start < len(words) and ASSIGNMENT.match(words[start]):
		start += 1
	# PWD=x; export PWD=x; unset PWD; . ./env.sh; pushd: what runs next has a folder or a PWD only the shell knows.
	first = words[start] if start < len(words) else None
	if any(word.startswith("PWD=") for word in words[:start]) or first in SHELL_MOVES or (first in SHELL_SETS
			and any(word == "PWD" or word.startswith("PWD=") for word in words[start:])):
		return None
	if start == len(words):
		return folder
	if words[start] != "cd":
		found.append((folder, list(words)))
		return folder
	targets = [word for word in words[start + 1:] if not word.startswith("-") or word == "-"]
	if folder is None or not targets or targets[0] == "-" or any(char in targets[0] for char in "$`"):
		return None
	return posixpath.normpath(posixpath.join(folder, targets[0]))

def _unwrapped(words, variables=None):
	"""The words of the command itself: without the variables set for it and the programs that run it (env, time...).

	`variables`, a dict: gets the variables set for it (VAR=value, before it or after env). Nothing when env runs it
	in another folder or splits its words (-C, -S): only env knows what runs. With `variables`, nothing either when env
	clears or unsets variables (-i, -u): its environment, its $(PWD), only env knows.
	"""
	index = 0
	while index < len(words):
		if ASSIGNMENT.match(words[index]):
			if variables is not None:
				name, _, value = words[index].partition("=")
				variables[name] = value
			index += 1
		elif posixpath.basename(words[index]) in WRAPPERS:
			wrapper = posixpath.basename(words[index])
			index += 1
			while index < len(words) and words[index].startswith("-"):
				if wrapper == "env" and words[index].startswith(("-C", "-S", "--chdir", "--split-string")):
					return []
				if wrapper == "env" and variables is not None and (words[index] == "-" or
						words[index].startswith(("-i", "-u", "--i", "--u"))):
					return []
				index += 2 if words[index] in ("-u", "-n", "--unset") else 1
		else:
			break
	return words[index:]

def compiles_with_o(words):
	"""Whether the command `words` compiles C with -O: a compiler as its command word (after VAR=..., env, time...),
	-c or a .c file (a link, or -M and -E, compile nothing), and its last -O is not -O0."""
	words = _unwrapped(words)
	if not words or not C_COMPILER.fullmatch(posixpath.basename(words[0])):
		return False
	options = words[1:]
	if not ("-c" in options or any(word.endswith(".c") for word in options)) or {"-E", "-M", "-MM"} & set(options):
		return False
	levels = [word for word in options if LEVEL.fullmatch(word)]
	return bool(levels) and not (levels[-1][2:].isdigit() and int(levels[-1][2:]) == 0)

# make 4.3's options (main.c), a long one by what it means: its letter, or its name when it has none. A long option may
# be shortened to the start of only one of them (--env); one make does not know, or too short (--e), stops make.
SHORT_OPTIONS = "bBCdeEfhiIjklLmnoOpqrRsStvwW"
LONG_OPTIONS = {"always-make": "B", "environment-overrides": "e", "eval": "E", "help": "h", "ignore-errors": "i",
	"keep-going": "k", "check-symlink-times": "L", "just-print": "n", "dry-run": "n", "recon": "n",
	"print-data-base": "p", "question": "q", "no-builtin-rules": "r", "no-builtin-variables": "R", "silent": "s",
	"quiet": "s", "no-keep-going": "S", "stop": "S", "touch": "t", "version": "v", "print-directory": "w",
	"directory": "C", "file": "f", "makefile": "f", "include-dir": "I", "jobs": "j", "load-average": "l",
	"max-load": "l", "old-file": "o", "assume-old": "o", "output-sync": "O", "what-if": "W", "new-file": "W",
	"assume-new": "W", "debug": "debug", "jobserver-auth": "jobserver-auth", "jobserver-fds": "jobserver-fds",
	"trace": "trace", "no-print-directory": "no-print-directory", "sync-mutex": "sync-mutex", "no-silent": "no-silent",
	"warn-undefined-variables": "warn-undefined-variables"}
# The options that need a value: glued to the letter or after = (-Clibft, --directory=libft), else the next word. -O
# and --debug take one only glued (-Otarget; -O target: target is a goal); -j and -l the next word when it is a
# number (-j 4, -l 2.5).
WITH_VALUE = {"C", "f", "I", "o", "W", "E", "jobserver-auth", "jobserver-fds", "sync-mutex"}
GLUED_VALUE = {"O", "debug", "j", "l"}
# A make given one of these runs no recipe (-n, -q, -t) or builds nothing (--help, --version): not followed.
NO_RECIPE = {"h", "n", "q", "t", "v"}
# The options that change what make reads (its variables, rules, makefiles, the files it remakes): kept in what a
# plain make is given, its make -n has them too. The others only change what it prints or how fast.
KEPT = {"e", "r", "R"}
KEPT_WITH_VALUE = {"f", "I", "o", "W"}

def _long_option(name):
	"""What the long option `name` (without --) means to make (LONG_OPTIONS), or None: make does not know it."""
	if name in LONG_OPTIONS:
		return LONG_OPTIONS[name]
	meanings = {meaning for option, meaning in LONG_OPTIONS.items() if option.startswith(name)}
	return meanings.pop() if len(meanings) == 1 else None

def _make_call(words):
	"""(folders of its -C, what it is given: goals, VAR=value, -f and the options that change what make reads (-e,
	-r, -R, -I, -o, -W, --eval), the variables set for it: VAR=value before it or after env) when `words` runs
	make, read as make 4.3 reads its options; else None, also for a make that builds nothing or stops on its
	options."""
	variables = {}
	words = _unwrapped(words, variables)
	if not words or posixpath.basename(words[0]) not in ("make", "gmake"):
		return None
	folders, given, index = [], [], 1
	while index < len(words):
		word = words[index]
		index += 1
		if word == "--":
			# What follows is goals and VAR=value, even a word that starts with -: kept after --.
			given += ["--", *words[index:]] if words[index:] else []
			break
		options = []
		if word.startswith("--"):
			name, equal, value = word[2:].partition("=")
			options.append((_long_option(name), value if equal else None))
		elif word.startswith("-") and len(word) > 1:
			for position, letter in enumerate(word[1:], 1):
				glued = letter in WITH_VALUE or letter in GLUED_VALUE
				value = (word[position + 1:] or None) if glued else None
				options.append((letter if letter in SHORT_OPTIONS else None, value))
				if glued:
					break
		else:
			given.append(word)
			continue
		for meaning, value in options:
			if meaning is None or meaning in NO_RECIPE or (value is not None and meaning not in WITH_VALUE
					and meaning not in GLUED_VALUE):
				return None
			if meaning in WITH_VALUE and value is None:
				if index == len(words):
					return None
				value, index = words[index], index + 1
			elif value is None and index < len(words) and words[index] and (meaning == "j" and words[index].isdigit()
					or meaning == "l" and words[index][0] in "0123456789."):
				index += 1
			if meaning == "C":
				folders.append(value)
			elif meaning == "E":
				given.append(f"--eval={value}")
			elif meaning in KEPT_WITH_VALUE:
				given += [f"-{meaning}", value]
			elif meaning in KEPT:
				given.append(f"-{meaning}")
	return folders, given, variables

def _passed_down(given):
	"""(the options of `given` a make passes down in MAKEFLAGS to every make it runs, -e, -r, -R and --eval; whether it
	passes down what only make knows the meaning of there: variables, -I)."""
	flags, more, index = [], False, 0
	while index < len(given):
		word = given[index]
		index += 1
		if word == "--":
			more = more or any("=" in rest for rest in given[index:])
			break
		if word in ("-f", "-I", "-o", "-W"):
			more, index = more or word == "-I", index + 1
		elif word in ("-e", "-r", "-R") or word.startswith("--eval="):
			flags.append(word)
		elif "=" in word:
			more = True
	return tuple(flags), more

# Whether the make of the PATH prints the Reaping lines optimized() reads, by its path: asked once (_reaps()).
_REAPS = {}

def _reaps(where):
	"""Whether make -n --debug=j shows, as REAPED reads it, the end of a line it runs (+true, in a Makefile of ours in
	a temporary folder in `where`, removed after): asked once. Another make, or another form: False, and optimized()
	follows no plain make (what a + line printed could not be told from the lines of its make)."""
	make = shutil.which("make")
	if make not in _REAPS:
		folder = tempfile.mkdtemp(prefix="reaps-", dir=where)
		try:
			with open(os.path.join(folder, "Makefile"), "w") as stream:
				stream.write("all:\n\t+@true\n")
			env = {**{name: value for name, value in os.environ.items() if name not in ("MAKE", "MAKELEVEL")},
				"MAKEFLAGS": "", "GNUMAKEFLAGS": "", "LC_ALL": "C", "LANG": "C"}
			done = run_program("make", ["-C", folder, "-n", JOBS], timeout=60, text=True, env=env)
			_REAPS[make] = (make is not None and done.failed is None and not done.timed_out and done.code == 0
				and any(REAPED.fullmatch(line) for line in done.stdout.splitlines()))
		finally:
			shutil.rmtree(folder, ignore_errors=True)
	return _REAPS[make]

@dataclass
class _Make:
	"""A make whose lines make -n -B shows: its folder and its PWD (None: only make knows), the options it passes
	down, whether it passes down what only make knows the meaning of (variables, -I), the PID its marked make said.

	Since the last line of it that make ran ended (its Reaping line): the plain makes found in its lines (`found`),
	how many of them come in its first line (`first`: no child of make runs before it, it is its own) and before or
	in its last line with $(MAKE) (`opener`, None: no such line), the makes that line starts ([(folder, PWD,
	options, more, folder of its shell)]), whether a marked make started (`child`: what is printed until the Reaping
	line is not its own). `choices`: the makes it may be (a line that starts several), until it says where it goes;
	`said`: it did.
	"""
	folder: str = None
	pwd: str = None
	flags: tuple = ()
	more: bool = True
	pid: str = None
	choices: list = field(default_factory=list)
	found: list = field(default_factory=list)
	first: int = None
	opener: int = None
	starts: list = field(default_factory=list)
	child: bool = False
	said: bool = False

	def be(self, started, pwd):
		"""This make is the one `started` describes, with the PWD its marked make said."""
		self.folder, _, self.flags, self.more = started[:4]
		self.pwd = pwd

def _children_flags(makeflags):
	"""What the MAKEFLAGS a marked make got says: None when make may print the lines of its children elsewhere
	(another --debug, -d, -Orecurse), else (whether it has --debug=j: it says where its lines end, whether it runs
	them at once: -j)."""
	words = makeflags.split()
	words = words[:words.index("--")] if "--" in words else words
	letters = words[0] if words and not words[0].startswith("-") else ""
	synced = [word.split("=")[-1].removeprefix("-O") for word in words if word.startswith(("-O", "--output-sync"))]
	if "d" in letters or any(word.startswith("--debug") and word != "--debug=j" for word in words) or any(
			mode not in ("target", "line", "none") for mode in synced):
		return None
	jobs = "j" in letters or any(word.startswith(("-j", "--jobs", "--jobserver")) for word in words)
	return "--debug=j" in words, jobs

def _read(output, top, entered, marker):
	"""What make -n -B --debug=j printed (`output`, Workspace.dry_run(children=True)) for the make `top` (a _Make):
	(whether a line compiles C with -O, the plain makes found in the lines of a make, [(its folder, its more, its
	options, then the call: folder, folders, given, before, inherited, direct, started)] in the order of their lines,
	{"children": the lines make ran, "tokens": make -j, "unsure": it is not printed as make 4.3 prints it, or cut}).
	Adds to `entered` the folders make says it enters, and those of the makes its $(MAKE) start.

	`marker`: Workspace.marked_make(), the $(MAKE) of each line. Each make it runs says where its lines start and
	end: they are its own, its PWD is known, and so is its folder when the line that ran it starts one make (several:
	the one its "Entering directory" names; else only make knows, none of its plain makes is followed), with its
	MAKELEVEL and MAKEFLAGS (_children_flags(): a level set again, or no --debug=j, its plain makes are not
	followed). make runs one line at a time, and its Reaping line ends it: since the one before, the lines of the
	make are its own up to that line, then come what that line printed. Its own up to the line with $(MAKE) (its
	marker: what follows is what its shell printed, its make between start and end); without one (a + line, a MAKE
	the Makefile sets) where what the line printed starts only make knows: only the first line is surely its own.
	What make printed on its errors (after "<marker>: errors") is read for compiles only.
	"""
	column = r"\x1f([^\x1f]*)"
	marks = re.compile(re.escape(marker) + rf": (start|end) (\d+)(?:{column * 3}\x1f(.*))?$") if marker else None
	stack, kept, info = [top], [], {"children": 0, "tokens": False, "unsure": False}
	lines = output.replace("\\\n", " ").splitlines()
	errors = lines.index(f"{marker}: errors") if marker and f"{marker}: errors" in lines else len(lines)
	for number, line in enumerate(lines[:errors]):
		make = stack[-1]
		mark = marks.search(line) if marks else None
		moved = ENTERING.match(line)
		if mark and mark[1] == "start":
			if not make.child:
				# What follows its line with $(MAKE) is what the shell of that line printed (an echo before the make).
				make.found, make.child = make.found[:make.opener if make.opener is not None else make.first or 0], True
			cwd = os.path.realpath(mark[3] or "/")
			started = [run for run in make.starts if run[4] in (cwd, None)] if make.opener is not None else []
			child = _Make(pid=mark[2], pwd=mark[4] or None, choices=started)
			flags = _children_flags(mark[6] or "")
			if flags is None:
				info["unsure"] = True
				break
			info["tokens"] = info["tokens"] or flags[1]
			if not flags[0]:
				# MAKEFLAGS= $(MAKE): its make says nothing of the lines it runs; only make knows which are its own.
				child.choices = []
			elif len(started) == 1 and started[0][0] is not None:
				child.be(started[0], child.pwd)
				entered.add(child.folder)
				# MAKELEVEL=0 $(MAKE), unset MAKELEVEL: a make whose level was set again; what it gets, only make knows.
				child.more = child.more or mark[5] != str(len(stack))
			stack.append(child)
		elif mark:
			if len(stack) == 1 or make.pid != mark[2] or make.child:
				info["unsure"] = True
				break
			kept += make.found
			stack.pop()
			stack[-1].child = True
		elif REAPED.fullmatch(line):
			info["children"] += 1
			if not make.child:
				kept += make.found[:make.opener if make.opener is not None else make.first or 0]
			else:
				kept += make.found
			make.found, make.first, make.opener, make.starts, make.child = [], None, None, [], False
		elif WAITING.fullmatch(line):
			continue
		elif TOKENS.search(line):
			info["tokens"] = True
		elif CHILDREN.search(line):
			info["unsure"] = True
		elif moved:
			folder = os.path.realpath(moved[3])
			entered.add(folder)
			if len(stack) > 1 and not make.child and not make.said and moved[2] == "Entering":
				make.said = True
				chosen = [run for run in make.choices if run[0] == folder]
				if make.folder is None and len(chosen) == 1:
					make.be(chosen[0], make.pwd)
				# make: without [N]: a make whose MAKELEVEL was set again; what it gets, only make knows.
				make.more = make.more or not moved[1]
		elif not MESSAGE.match(line):
			commands = shell_commands(line)
			if any(compiles_with_o(words) for _, words in commands):
				return True, [], info
			if make.child:
				continue
			direct, starts = without_shell(line), []
			for folder, words in commands:
				call = _make_call(words)
				if call is None or make.folder is None or folder is None:
					if call is not None or (marker and any(marker in word for word in words)):
						# A make that runs where, or with what, only the shell knows (env -u MAKELEVEL $(MAKE)).
						starts.append((None, None, (), True, None))
					continue
				folders, given, before = call
				shell = os.path.realpath(os.path.join(make.folder, folder))
				target = os.path.realpath(os.path.join(shell, *folders))
				# Its environment: the variables set before it (not those of this make -n: the Makefile that runs
				# it may have changed them, CFLAGS = ..., unexport CFLAGS), and its PWD.
				inherited = {name: value for name, value in before.items() if not TESTER_SET.fullmatch(name)}
				options, gives = _passed_down(given)
				started = (target, make.pwd if direct else shell, (*make.flags, *options),
					make.more or gives or bool(inherited), shell)
				starts.append(started)
				make.found.append((number, make.folder, make.more, make.flags, folder, folders, given, before,
					inherited, direct, started))
			make.first = len(make.found) if make.first is None else make.first
			if marker is not None and marker in line:
				make.opener, make.starts = len(make.found), starts
	if len(stack) > 1 or top.child:
		info["unsure"] = True
	elif not info["unsure"]:
		kept += top.found
	# What make printed on its errors: a line of make (2>&1 on a $(MAKE)) or what a line printed, no line of its own.
	for line in lines[errors + 1:]:
		if any(compiles_with_o(words) for _, words in shell_commands(line)):
			return True, [], info
	return False, [call[1:] for call in sorted(kept, key=lambda call: call[0])], info

def optimized(workspace, *goals):
	"""Whether make compiles C with -O for these goals: read in the commands make -n shows, never in what the build
	printed (an echo may print "cc -O2"). Nothing is built again.

	Only here, make -n -B runs with --debug=j (make says where each line it runs ends: its Reaping line), in a
	throwaway copy (Workspace.dry_run(children=True)), and with MAKE in its environment set to
	Workspace.marked_make(): a small program of the tester, in its temporary folder (out of the copy, removed with
	it), that runs the make a $(MAKE) runs under make -n anyway, as it is given, nothing more, and prints where that
	make starts (its folder, PWD, MAKELEVEL, MAKEFLAGS) and where it ends. So the lines of each make are known: those
	of make, those of each $(MAKE) it ran, not what the shell of that line printed before or after it. A line make
	ran without that program (a + line, a MAKE the Makefile sets) hides where what it printed starts: of the lines
	of make since the line before, only the first is read for plain makes.

	make -n does not show what a plain make would run (make -C libft, cd libft && make, make $(NAME), make -f
	other.mk): make -n -B runs in each folder such a make enters, with its goals, VAR=value, -f and the options that
	change what it reads (-e, -r, -R, -I, -o, -W, --eval), those its make passes down in MAKEFLAGS (-e, -r, -R,
	--eval), in its environment the variables set before it (CFLAGS=-O2 make -C libft) as the shell gives them (a
	Makefile that sets one still wins, as in the build, but with -e), and the PWD make gives it: the one of its make
	when make runs the line itself (without_shell), else the folder of the shell, after its cd. Then for the plain
	makes it finds there. A folder a $(MAKE) entered is not read again (make -n showed it), but the project's own
	folder is, for each other set of goals, VAR=value, -f and variables (MAX_FOLDERS at most).

	Not followed, its -O is not seen (KO), as only make knows what it would do: a plain make of a make given variables
	(before it or VAR=value) or -I (what they mean there depends on the Makefile between: CFLAGS = ..., unexport,
	MAKEOVERRIDES), of a $(MAKE) whose folder or level (MAKELEVEL set again, env -u MAKELEVEL) only make knows or
	that does not say where its lines end (MAKEFLAGS= $(MAKE)); one make runs itself where only make knows its PWD
	(SHELL_SETTINGS in a copy that names PWD); one in a folder out of the copy or that only the shell knows
	($(dirname ...), a script); one whose variables only the shell knows ($$X) or would change make, the shell or
	$(PWD) (UNFOLLOWED); one that builds nothing (-n, -q, -t) or stops on its options; one in what a line make ran
	printed, or on its errors. And no plain make at all when the lines make prints cannot be trusted to say whose
	they are: a make that does not print its Reaping lines as make 4.3 does (_reaps(): make 3.81 prints the same
	lines, but another make may not; --debug=j refused), a line of its children in another form, an output cut; or,
	with a line make ran, make -j (job tokens), -Orecurse, another --debug or -d (MIXED in the copy or GNUMAKEFLAGS,
	or in the MAKEFLAGS a marked make got).

	Known limits, that may give a wrong WARN: what a line make runs prints counts as a compile when it reads as one
	(+echo cc -O2 -c x.c, a $(MAKE) piped through sed); what a Makefile exports (export CFLAGS = ...,
	.EXPORT_ALL_VARIABLES, export in the line) or adds to MAKEFLAGS (-e) does not reach the plain make followed, and
	that make -n runs at MAKELEVEL 0 (ifeq ($(MAKELEVEL),0)). Each run costs a make -n: ask only when it matters
	(calloc found).
	"""
	root = os.path.realpath(workspace.path)
	marker = workspace.marked_make()
	todo, asked, entered, passed, settings = [((goal,), (), ".") for goal in goals], set(), set(), {}, []
	while todo:
		job = todo.pop(0)
		asked.add(job)
		args, variables, standing = job
		_, output = workspace.dry_run(*args, environ=dict(variables), where=standing, children=True)
		flags, more = passed.get(job, ((), False))
		top = _Make(os.path.realpath(os.path.join(root, args[1]) if args[:1] == ("-C",) else root),
			os.path.normpath(os.path.join(root, standing)), flags, more)
		compiled, calls, info = _read(output, top, entered, marker)
		if compiled:
			return True
		if not calls:
			continue
		if not settings:
			names, sets, mixed = _settings(root)
			mixed = mixed or MIXED.search(os.environ.get("GNUMAKEFLAGS", "").encode(errors="replace")) is not None
			settings.append((names, sets, mixed, _reaps(workspace.root)))
		names, sets, mixed, reaps = settings[0]
		# No Reaping line in the form make 4.3 prints: what a line make ran printed could be anywhere.
		if not reaps or info["unsure"] or (info["children"] and (not marker or info["tokens"] or mixed)):
			continue
		for folder_of, more_of, flags_of, folder, folders, given, before, inherited, direct, started in calls:
			target, pwd, options, more, _ = started
			if more_of or any(char in part for part in (folder, *folders, *before.values()) for char in "$`") or any(
					UNFOLLOWED.fullmatch(name) for name in before):
				continue
			if target != root and (target in entered or not target.startswith(root + os.sep) or not os.path.isdir(target)):
				continue
			if direct and pwd != folder_of:
				# make runs it itself: the PWD of its make, unless SHELL, .SHELLFLAGS, .ONESHELL, IFS or PWD are set
				# somewhere (the shell, another PWD); that matters only when something names PWD.
				if names and (sets or pwd is None):
					continue
				pwd = pwd or folder_of
			if pwd != root and not pwd.startswith(root + os.sep):
				continue
			# The project's folder: as its goals were asked (make all is make -n -B all), so make all in all ends.
			arguments = (*flags_of, *given)
			job = (arguments if target == root else ("-C", os.path.relpath(target, root), *arguments),
				tuple(sorted(inherited.items())), os.path.relpath(pwd, root))
			if job not in asked and job not in todo and len(asked) + len(todo) < 1 + MAX_FOLDERS:
				passed[job] = (options, more)
				todo.append(job)
	return False

# A compiler may turn a loop into one of these: a warning, not an error.
BUILTINS = {"memset", "memcpy", "memmove", "memcmp", "strlen", "bzero"}

def nm(*args, cwd=None):
	"""The lines of nm, or None when it cannot run."""
	try:
		done = subprocess.run(["nm", *args], capture_output=True, text=True, errors="replace", timeout=60, cwd=cwd)
	except (OSError, subprocess.TimeoutExpired):
		return None
	return done.stdout.splitlines() if done.returncode == 0 else None

def symbol(name):
	"""A name of nm without its version (write@GLIBC_2.2.5) nor the _ macOS puts before it."""
	name = name.split("@")[0]
	return name[1:] if sys.platform == "darwin" and name.startswith("_") else name

# The first line the README must have, with the logins.
FIRST_LINE = re.compile(r"^(\*|_)This project has been created as part of the 42 curriculum by (?P<logins>[^*_]+?)\.?\1\.?\s*$")
AI_WORDS = re.compile(r"\b(AI|IA|LLM|ChatGPT|GPT|Claude|Copilot|Gemini)\b|artificial intelligence|intelligence artificielle",
	re.IGNORECASE)

def readme_sections(text):
	"""[(title, content)] for the titles with # and the underlined ones."""
	sections, title, body = [], None, []
	lines = text.splitlines()
	for number, line in enumerate(lines):
		underlined = number + 1 < len(lines) and re.match(r"^\s*(=+|-+)\s*$", lines[number + 1]) and line.strip()
		heading = re.match(r"^\s*#{1,6}\s+(.*)$", line)
		if heading or underlined:
			if title is not None:
				sections.append((title, "\n".join(body)))
			title, body = (heading.group(1) if heading else line).strip(), []
		elif not re.match(r"^\s*(=+|-+)\s*$", line):
			body.append(line)
	if title is not None:
		sections.append((title, "\n".join(body)))
	return sections

def readme(workspace, result, learners=1):
	"""The README the subject asks for, as every subject does: there, its first line with the login of each of
	the `learners` (1 or 2), its sections, the use of AI. Return its text for the tester's own checks, or None."""
	group = "README"
	path = next((workspace.path / name for name in ("README.md", "readme.md", "Readme.md")
		if (workspace.path / name).is_file()), None)
	if path is None:
		result.add("readme.exists", group, t("README.md at the root"), KO, t("no README.md"))
		return None
	result.add("readme.exists", group, t("README.md at the root"), OK)
	text = path.read_text(encoding="utf-8", errors="replace")
	first = FIRST_LINE.match(text.splitlines()[0] if text.strip() else "")
	if learners == 1:
		label, line = t("First line in italics with the login"), "<login>"
	else:
		label, line = t("First line in italics with the logins"), "<login1>, <login2>"
	result.add("readme.first_line", group, label, OK if first else KO, "" if first else t("expected: {line}",
		line=f"*This project has been created as part of the 42 curriculum by {line}.*"))
	if learners > 1:
		logins = [login for login in re.split(r",|\band\b|\bet\b", first.group("logins")) if login.strip()] if first else []
		result.add("readme.learners", group, t("Two learners"), OK if len(logins) == 2 else WARN,
			"" if len(logins) == 2 else t("the subject asks for exactly 2 learners: {count} found", count=len(logins)))
	sections = readme_sections(text)
	titles = [title for title, _ in sections]
	absent = [name for name, pattern in (("Description", r"description"), ("Instructions", r"instructions?"),
		("Resources", r"res+ources?")) if not any(re.search(pattern, title, re.IGNORECASE) for title in titles)]
	result.add("readme.sections", group, t("Sections Description, Instructions, Resources"), KO if absent else OK,
		t("missing: {sections}", sections=", ".join(absent)) if absent else "")
	resources = "\n".join(body for title, body in sections if re.search(r"res+ources?", title, re.IGNORECASE))
	result.add("readme.ai", group, t("Use of AI said in Resources"), OK if AI_WORDS.search(resources) else WARN,
		"" if AI_WORDS.search(resources) else t("the subject asks for which tasks and which parts AI was used"))
	return text

# What would make git read another repository than the one of the folder (set in a git hook, say).
GIT_REDIRECTS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY")

def pushed(folder, depth=0):
	"""The files git would push from `folder`, relative to it: tracked, or untracked and not ignored, with those
	of its submodules; None when git cannot tell (no git, not in a repository, unsafe, nothing listed)."""
	env = {key: value for key, value in os.environ.items() if key not in GIT_REDIRECTS}
	env.update(LC_ALL="C", LANG="C", GIT_OPTIONAL_LOCKS="0")
	try:
		done = subprocess.run(["git", "-C", str(folder), "ls-files", "-co", "--exclude-standard", "-z", "--", "."],
			capture_output=True, timeout=60, env=env, stdin=subprocess.DEVNULL)
	except (OSError, subprocess.TimeoutExpired):
		return None
	names = [os.fsdecode(name) for name in done.stdout.split(b"\0") if name]
	if done.returncode != 0 or not names:
		return None
	files = []
	for name in names:
		path = folder / name
		if name.endswith("/"):
			# A repository inside, never added (a tester cloned there): git would not push its files.
			continue
		if path.is_dir() and not path.is_symlink():
			# A submodule: its own files.
			inner = pushed(path, depth + 1) if depth < 8 else None
			files += [f"{name}/{inner_name}" for inner_name in inner or ()]
		else:
			files.append(name)
	return files

def norm(workspace, result, norminette):
	group = t("Norm")
	command = shutil.which(norminette) or (norminette if os.access(norminette, os.X_OK) else None)
	if command is None:
		result.add("norm", group, t("Norminette on the .c and .h files"), SKIP, t("norminette not found"))
		return
	# At 42 the norm is checked on the repository pushed: in a git repository, only what git would push.
	found = pushed(workspace.source)
	if found is None:
		label = t("Norminette on all the .c and .h files")
		paths = (path.relative_to(workspace.path) for path in workspace.path.rglob("*"))
	else:
		label = t("Norminette on the .c and .h files git would push")
		paths = (Path(name) for name in found)
	# Only what was copied: never a file deleted since, nor a dot folder.
	files = sorted({str(workspace.path / path) for path in paths if path.suffix in (".c", ".h")
		and not any(part.startswith(".") for part in path.parts) and (workspace.path / path).is_file()})
	if not files:
		result.add("norm", group, label, SKIP, t("no file to check"))
		return
	try:
		done = subprocess.run([command, *files], capture_output=True, text=True, errors="replace", timeout=120,
			cwd=workspace.path)
	except (OSError, subprocess.TimeoutExpired) as error:
		result.add("norm", group, label, SKIP, t("cannot run it: {error}", error=error))
		return
	output = done.stdout.replace(str(workspace.path) + "/", "")
	errors = [line for line in output.splitlines() if "Error" in line]
	if done.returncode == 0 and not errors:
		result.add("norm", group, label, OK)
	else:
		result.add("norm", group, label, KO, tail("\n".join(errors) or output, 15))
