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
		_relink(workspace, result, make)
		_clean(workspace, result, make)
	result.push_swap = workspace.program("push_swap")
	_bonus(workspace, result, code)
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
	if workspace.program("push_swap") is None:
		workspace.make()
		result.push_swap = workspace.program("push_swap")

def _norm(workspace, result, norminette):
	group = t("Norm")
	label = t("Norminette on the .c and .h files")
	command = shutil.which(norminette) or (norminette if os.access(norminette, os.X_OK) else None)
	if command is None:
		result.add("norm", group, label, SKIP, t("norminette not found"))
		return
	files = sorted(str(path) for path in workspace.path.rglob("*") if path.suffix in (".c", ".h")
		and not any(part.startswith(".") for part in path.relative_to(workspace.path).parts))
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
