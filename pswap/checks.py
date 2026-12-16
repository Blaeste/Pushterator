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
import re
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
	only asks whether it is there and how old it is. `ignore(folder, names)`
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
			mode = entry.stat(follow_symlinks=False).st_mode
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

	def dry_run(self, *args):
		"""(exit code, the commands) of make -n -B with these arguments: what make would run to build all again.

		In a scratch copy: even with -n, make runs the commands of the files a
		Makefile includes (the .d), of $(shell) and of the lines with a +. The
		answer names the folders of this copy, as if make had run here, and is
		kept, for the checks that ask the same thing. When there can be no
		scratch copy, make runs here.
		"""
		if args not in self.dry_runs:
			try:
				with self.scratch() as scratch:
					status, output = scratch.make("-n", "-B", *args)
					# make says the real folder, when the temporary one is behind a link (on a Mac).
					output = output.replace(str(scratch.path.resolve()), str(self.path.resolve()))
					self.dry_runs[args] = status, output.replace(str(scratch.path), str(self.path))
			except OSError:
				self.dry_runs[args] = self.make("-n", "-B", *args)
		return self.dry_runs[args]

	def make(self, *args, timeout=300):
		"""Run make in the copy; return (exit code, what it printed: its output, then its errors). Its messages in
		English. Past what a run of the suites may print (run.MAX_OUTPUT), it is stopped."""
		env = dict(os.environ, LC_ALL="C", LANG="C", MAKEFLAGS="")
		done = run_program("make", ["-C", str(self.path), *args], timeout=timeout, text=True, env=env)
		if done.failed is not None:
			return 127, t("make cannot run: {error}", error=done.failed)
		if done.timed_out:
			return 124, t("make took more than {seconds} s", seconds=timeout)
		output = done.stdout + done.stderr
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
