"""The project of the student: a copy built with make, its Makefile checked, the norm.

The project itself is never touched: everything happens in a copy, made
without what make builds (.o, .a, push_swap, checker), so that make starts
from nothing. Each check gives OK or KO; WARN (to look at) and SKIP (could
not be checked) are not counted.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from pswap.i18n import t

OK, KO, WARN, SKIP = "OK", "KO", "WARN", "SKIP"
PROGRAMS = ("push_swap", "checker")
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
	"""The checks, and the programs built (None when they could not be)."""
	checks: list = field(default_factory=list)
	push_swap: Path = None
	checker: Path = None
	on_check: object = None

	def add(self, key, group, label, status, detail=""):
		check = Check(key, group, label, status, detail)
		self.checks.append(check)
		if self.on_check is not None:
			self.on_check(check)
		return check

def _tail(text, lines=12):
	return "\n".join(text.strip().splitlines()[-lines:])

class Workspace:
	"""A copy of the project in a temporary folder."""

	def __init__(self, source):
		self.source = Path(source).resolve()
		self.root = Path(tempfile.mkdtemp(prefix="pushterator-"))
		self.path = self.root / (self.source.name or "project")

		def ignore(folder, names):
			skipped = {name for name in names if name == ".git" or name.endswith((".o", ".a"))
				or name.startswith("pushterator")}
			if Path(folder).resolve() == self.source:
				skipped |= {name for name in names if name in PROGRAMS}
			return skipped

		shutil.copytree(self.source, self.path, symlinks=True, ignore=ignore)

	def make(self, *args, timeout=300):
		"""Run make in the copy; return (exit code, what it printed). Its messages in English."""
		env = dict(os.environ, LC_ALL="C", LANG="C", MAKEFLAGS="")
		try:
			done = subprocess.run(["make", "-C", str(self.path), *args], capture_output=True, text=True,
				errors="replace", timeout=timeout, env=env, stdin=subprocess.DEVNULL)
		except subprocess.TimeoutExpired:
			return 124, t("make took more than {seconds} s", seconds=timeout)
		except OSError as error:
			return 127, t("make cannot run: {error}", error=error)
		return done.returncode, done.stdout + done.stderr

	def program(self, name):
		path = self.path / name
		return path if path.is_file() and os.access(path, os.X_OK) else None

	def objects(self):
		return sorted(path.relative_to(self.path).as_posix() for path in self.path.rglob("*.o"))

	def stamp(self, name):
		try:
			return (self.path / name).stat().st_mtime_ns
		except OSError:
			return None

	def cleanup(self):
		shutil.rmtree(self.root, ignore_errors=True)

def _makefile(workspace):
	"""The Makefile without its comments, or None."""
	for name in ("Makefile", "makefile", "GNUmakefile"):
		path = workspace.path / name
		if path.is_file():
			lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
			return "\n".join(line.split("#", 1)[0] for line in lines)
	return None

def _has_rule(code, rule):
	return re.search(rf"^(?:[^:=\n]*\s)?{rule}(?:\s[^:=\n]*)?\s*::?(?!=)", code, re.MULTILINE) is not None

def check_project(workspace, norminette="norminette", on_check=None):
	"""Build push_swap (and checker) in the copy and check the Makefile and the norm."""
	result = ProjectResult(on_check=on_check)
	make = t("Makefile")
	code = _makefile(workspace)
	if code is None:
		result.add("make.build", make, t("make builds push_swap"), KO, t("no Makefile at the root"))
		_norm(workspace, result, norminette)
		return result
	name_ok = re.search(r"^\s*NAME\s*[:?+]?=\s*push_swap\s*$", code, re.MULTILINE) is not None
	result.add("make.name", make, t("NAME is push_swap"), OK if name_ok else KO,
		"" if name_ok else t("the program must be called push_swap"))
	missing = [rule for rule, pattern in (("$(NAME)", r"(?:\$\(NAME\)|\$\{NAME\}|push_swap)"), ("all", "all"),
		("clean", "clean"), ("fclean", "fclean"), ("re", "re")) if not _has_rule(code, pattern)]
	result.add("make.rules", make, t("Rules $(NAME), all, clean, fclean, re"), KO if missing else OK,
		t("missing: {rules}", rules=", ".join(missing)) if missing else "")
	status, output = workspace.make()
	built = workspace.program("push_swap")
	if status != 0 or built is None:
		detail = _tail(output) if status != 0 else t("make ends without a push_swap program at the root")
		result.add("make.build", make, t("make builds push_swap"), KO, detail)
	else:
		result.add("make.build", make, t("make builds push_swap"), OK)
	_compile_lines(workspace, result, make)
	if built is not None:
		# Before clean: the .o files are read for the globals.
		_globals(workspace, result)
		_externals(workspace, result, "push_swap", "code.externals")
		_relink(workspace, result, make)
		_clean(workspace, result, make)
	result.push_swap = workspace.program("push_swap")
	_bonus(workspace, result, code)
	_readme(workspace, result)
	_norm(workspace, result, norminette)
	return result

def _compile_lines(workspace, result, group):
	"""The compiler and its flags, read from the commands make would run."""
	_, output = workspace.make("-n", "-B", "all")
	lines = [line for line in output.splitlines() if COMPILER.match(line)]
	if not lines:
		reason = t("no compile command readable with make -n")
		result.add("make.cc", group, t("Compiled with cc"), SKIP, reason)
		result.add("make.flags", group, t("Flags -Wall -Wextra -Werror"), SKIP, reason)
		return
	compilers = sorted({os.path.basename(COMPILER.match(line).group(1)) for line in lines} - {"cc"})
	result.add("make.cc", group, t("Compiled with cc"), KO if compilers else OK,
		t("the subject asks for cc, the Makefile uses {compilers}", compilers=", ".join(compilers)) if compilers else "")
	compiles = [line for line in lines if " -c " in f" {line} "] or lines
	missing = sorted({flag for line in compiles for flag in FLAGS if flag not in line.split()}, key=FLAGS.index)
	result.add("make.flags", group, t("Flags -Wall -Wextra -Werror"), KO if missing else OK,
		t("missing: {flags}", flags=" ".join(missing)) if missing else "")

def _relink(workspace, result, group):
	before = workspace.stamp("push_swap")
	_, output = workspace.make()
	relinked = workspace.stamp("push_swap") != before or any(COMPILER.match(line) for line in output.splitlines())
	result.add("make.relink", group, t("No relink"), KO if relinked else OK,
		t("a second make builds again although nothing changed") if relinked else "")

def _clean(workspace, result, group):
	problems = []
	if workspace.make("clean")[0] != 0:
		problems.append(t("make clean fails"))
	left = workspace.objects()
	if left:
		problems.append(t("{count} .o file(s) left, like {file}", count=len(left), file=left[0]))
	if workspace.program("push_swap") is None:
		problems.append(t("clean must keep push_swap"))
	result.add("make.clean", group, t("clean removes the .o files and keeps push_swap"), KO if problems else OK,
		"\n".join(problems))
	problems = []
	if workspace.make("fclean")[0] != 0:
		problems.append(t("make fclean fails"))
	if workspace.stamp("push_swap") is not None:
		problems.append(t("push_swap still there"))
	if workspace.objects():
		problems.append(t(".o files still there"))
	result.add("make.fclean", group, t("fclean removes push_swap and the .o files"), KO if problems else OK,
		"\n".join(problems))
	status, output = workspace.make("re")
	rebuilt = status == 0 and workspace.program("push_swap") is not None
	result.add("make.re", group, t("re builds push_swap again"), OK if rebuilt else KO,
		"" if rebuilt else _tail(output))
	if not rebuilt:
		workspace.make()

def _bonus(workspace, result, code):
	group = t("Bonus")
	label = t("make bonus builds checker")
	if not _has_rule(code, "bonus"):
		result.add("bonus.checker", group, label, SKIP, t("no bonus rule"))
		return
	status, output = workspace.make("bonus")
	result.checker = workspace.program("checker")
	if status != 0 or result.checker is None:
		result.add("bonus.checker", group, label, KO,
			_tail(output) if status != 0 else t("make bonus ends without a checker program at the root"))
	else:
		result.add("bonus.checker", group, label, OK)
		_externals(workspace, result, "checker", "bonus.externals", group)
	if workspace.program("push_swap") is None:
		workspace.make()
		result.push_swap = workspace.program("push_swap")

# The functions of the libc the subject allows, and those the program needs to start or the compiler adds.
ALLOWED = {"read", "write", "malloc", "free", "exit"}
RUNTIME = {"__libc_start_main", "__cxa_finalize", "__gmon_start__", "_ITM_deregisterTMCloneTable",
	"_ITM_registerTMCloneTable", "__stack_chk_fail", "_Jv_RegisterClasses", "dyld_stub_binder"}
# A compiler may turn a loop into one of these: a warning, not an error.
BUILTINS = {"memset", "memcpy", "memmove", "memcmp", "strlen", "bzero"}

def _nm(*args, cwd=None):
	"""The lines of nm, or None when it cannot run."""
	try:
		done = subprocess.run(["nm", *args], capture_output=True, text=True, errors="replace", timeout=60, cwd=cwd)
	except (OSError, subprocess.TimeoutExpired):
		return None
	return done.stdout.splitlines() if done.returncode == 0 else None

def _globals(workspace, result):
	"""No global variable: the data symbols of the .o files (a static inside a function is only a warning)."""
	group, label = t("Code"), t("No global variable")
	objects = [str(path) for path in workspace.path.rglob("*.o")]
	lines = _nm(*objects) if objects else None
	if lines is None:
		result.add("code.globals", group, label, SKIP, t("no object file to read with nm"))
		return
	globals_, statics = set(), set()
	for line in lines:
		parts = line.split()
		if len(parts) != 3:
			continue
		kind, name = parts[1], parts[2]
		if kind in "DBCGS":
			globals_.add(name)
		elif kind in "dbgs":
			# A static inside a function gets a suffix: name.0.
			(statics if "." in name else globals_).add(name.split(".")[0])
	if globals_:
		result.add("code.globals", group, label, KO, ", ".join(sorted(globals_)))
	elif statics:
		result.add("code.globals", group, label, WARN, t("static variables in functions: {names}",
			names=", ".join(sorted(statics))))
	else:
		result.add("code.globals", group, label, OK)

def _symbol(line):
	"""The name in a line of nm, without its version (write@GLIBC_2.2.5) nor the _ macOS puts before it."""
	name = line.split()[-1].split("@")[0]
	return name[1:] if sys.platform == "darwin" and name.startswith("_") else name

def _externals(workspace, result, program, key, group=None):
	"""Only read, write, malloc, free and exit from the libc: the undefined symbols of the program."""
	group = group or t("Code")
	label = t("Functions allowed by the subject ({program})", program=program)
	lines = _nm("-D", "-u", str(workspace.path / program)) or _nm("-u", str(workspace.path / program))
	if lines is None:
		result.add(key, group, label, SKIP, t("nm cannot read {program}", program=program))
		return
	names = {_symbol(line) for line in lines if line.split()}
	used = names - RUNTIME - ALLOWED
	forbidden, builtins = sorted(used - BUILTINS), sorted(used & BUILTINS)
	if forbidden:
		result.add(key, group, label, KO, t("not allowed: {names}", names=", ".join(forbidden)))
	elif builtins:
		result.add(key, group, label, WARN, t("{names}: maybe put there by the compiler", names=", ".join(builtins)))
	else:
		result.add(key, group, label, OK)

# The first line the README must have, with the logins.
FIRST_LINE = re.compile(r"^(\*|_)This project has been created as part of the 42 curriculum by (?P<logins>[^*_]+?)\.?\1\.?\s*$")
AI_WORDS = re.compile(r"\b(AI|IA|LLM|ChatGPT|GPT|Claude|Copilot|Gemini)\b|artificial intelligence|intelligence artificielle",
	re.IGNORECASE)

def _readme_sections(text):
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

def _readme(workspace, result):
	"""The README the subject asks for: its first line, its sections, AI, the algorithms and the thresholds."""
	group = "README"
	path = next((workspace.path / name for name in ("README.md", "readme.md", "Readme.md")
		if (workspace.path / name).is_file()), None)
	if path is None:
		result.add("readme.exists", group, t("README.md at the root"), KO, t("no README.md"))
		return
	result.add("readme.exists", group, t("README.md at the root"), OK)
	text = path.read_text(encoding="utf-8", errors="replace")
	first = FIRST_LINE.match(text.splitlines()[0] if text.strip() else "")
	result.add("readme.first_line", group, t("First line in italics with the logins"), OK if first else KO,
		"" if first else t("expected: {line}", line="*This project has been created as part of the 42 curriculum by <login1>, <login2>.*"))
	logins = [login for login in re.split(r",|\band\b|\bet\b", first.group("logins")) if login.strip()] if first else []
	result.add("readme.learners", group, t("Two learners"), OK if len(logins) == 2 else WARN,
		"" if len(logins) == 2 else t("the subject asks for exactly 2 learners: {count} found", count=len(logins)))
	sections = _readme_sections(text)
	titles = [title for title, _ in sections]
	absent = [name for name, pattern in (("Description", r"description"), ("Instructions", r"instructions?"),
		("Resources", r"res+ources?")) if not any(re.search(pattern, title, re.IGNORECASE) for title in titles)]
	result.add("readme.sections", group, t("Sections Description, Instructions, Resources"), KO if absent else OK,
		t("missing: {sections}", sections=", ".join(absent)) if absent else "")
	resources = "\n".join(body for title, body in sections if re.search(r"res+ources?", title, re.IGNORECASE))
	result.add("readme.ai", group, t("Use of AI said in Resources"), OK if AI_WORDS.search(resources) else WARN,
		"" if AI_WORDS.search(resources) else t("the subject asks for which tasks and which parts AI was used"))
	algorithms = re.search(r"algorithm|algorithme|strateg", text, re.IGNORECASE) and re.search(r"O\s*\(", text)
	result.add("readme.algorithms", group, t("The algorithms explained"), OK if algorithms else WARN,
		"" if algorithms else t("the subject asks for the algorithms chosen, with their complexity"))
	adaptive = re.search(r"disorder|désordre", text, re.IGNORECASE) and re.search(r"0[.,]2", text) and re.search(r"0[.,]5", text)
	result.add("readme.adaptive", group, t("The thresholds of the adaptive strategy"), OK if adaptive else WARN,
		"" if adaptive else t("the subject asks for the rationale of the thresholds (0.2 and 0.5 of disorder)"))

# What would make git read another repository than the one of the folder (set in a git hook, say).
GIT_REDIRECTS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY")

def _pushed(folder, depth=0):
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
			inner = _pushed(path, depth + 1) if depth < 8 else None
			files += [f"{name}/{inner_name}" for inner_name in inner or ()]
		else:
			files.append(name)
	return files

def _norm(workspace, result, norminette):
	group = t("Norm")
	command = shutil.which(norminette) or (norminette if os.access(norminette, os.X_OK) else None)
	if command is None:
		result.add("norm", group, t("Norminette on the .c and .h files"), SKIP, t("norminette not found"))
		return
	# At 42 the norm is checked on the repository pushed: in a git repository, only what git would push.
	pushed = _pushed(workspace.source)
	if pushed is None:
		label = t("Norminette on all the .c and .h files")
		paths = (path.relative_to(workspace.path) for path in workspace.path.rglob("*"))
	else:
		label = t("Norminette on the .c and .h files git would push")
		paths = (Path(name) for name in pushed)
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
		result.add("norm", group, label, KO, _tail("\n".join(errors) or output, 15))
