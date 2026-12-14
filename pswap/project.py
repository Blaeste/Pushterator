"""The project of the student: a copy built with make, its Makefile checked, the code, the README, the norm.

The project itself is never touched: everything happens in a copy, made
without what make builds (.o, .a, push_swap, checker), so that make starts
from nothing. Each check gives OK or KO; WARN (to look at) and SKIP (could
not be checked) are not counted. The checks every tester has are in the
kit's checks.py.
"""

import re
import sys
from dataclasses import dataclass
from pathlib import Path

from pswap.checks import (BUILTINS, KO, OK, SKIP, WARN, ProjectResult as KitResult, clean, compile_lines, has_rule,
	makefile, nm, norm, readme, relink, symbol, tail)
# What the tests and the visualizer import from here.
from pswap.checks import Check, Workspace  # noqa: F401
from pswap.i18n import t

@dataclass
class ProjectResult(KitResult):
	"""The checks, and the programs built (None when they could not be)."""
	push_swap: Path = None
	checker: Path = None

def check_project(workspace, norminette="norminette", on_check=None):
	"""Build push_swap (and checker) in the copy and check the Makefile and the norm."""
	result = ProjectResult(on_check=on_check)
	make = t("Makefile")
	code = makefile(workspace)
	if code is None:
		result.add("make.build", make, t("make builds push_swap"), KO, t("no Makefile at the root"))
		norm(workspace, result, norminette)
		return result
	name_ok = re.search(r"^\s*NAME\s*[:?+]?=\s*push_swap\s*$", code, re.MULTILINE) is not None
	result.add("make.name", make, t("NAME is push_swap"), OK if name_ok else KO,
		"" if name_ok else t("the program must be called push_swap"))
	missing = [rule for rule, pattern in (("$(NAME)", r"(?:\$\(NAME\)|\$\{NAME\}|push_swap)"), ("all", "all"),
		("clean", "clean"), ("fclean", "fclean"), ("re", "re")) if not has_rule(code, pattern)]
	result.add("make.rules", make, t("Rules $(NAME), all, clean, fclean, re"), KO if missing else OK,
		t("missing: {rules}", rules=", ".join(missing)) if missing else "")
	status, output = workspace.make()
	built = workspace.program("push_swap")
	if status != 0 or built is None:
		detail = tail(output) if status != 0 else t("make ends without a push_swap program at the root")
		result.add("make.build", make, t("make builds push_swap"), KO, detail)
	else:
		result.add("make.build", make, t("make builds push_swap"), OK)
	compile_lines(workspace, result, make)
	if built is not None:
		# Before clean: the .o files are read for the globals.
		_globals(workspace, result)
		_externals(workspace, result, "push_swap", "code.externals")
		relink(workspace, result, make, "push_swap")
		clean(workspace, result, make, "push_swap")
	result.push_swap = workspace.program("push_swap")
	_bonus(workspace, result, code)
	_readme(workspace, result)
	norm(workspace, result, norminette)
	return result

def _bonus(workspace, result, code):
	group = t("Bonus")
	label = t("make bonus builds checker")
	if not has_rule(code, "bonus"):
		result.add("bonus.checker", group, label, SKIP, t("no bonus rule"))
		return
	status, output = workspace.make("bonus")
	result.checker = workspace.program("checker")
	if status != 0 or result.checker is None:
		result.add("bonus.checker", group, label, KO,
			tail(output) if status != 0 else t("make bonus ends without a checker program at the root"))
	else:
		result.add("bonus.checker", group, label, OK)
		_externals(workspace, result, "checker", "bonus.externals", group)
	if workspace.program("push_swap") is None:
		workspace.make()
		result.push_swap = workspace.program("push_swap")

# The functions of the libc the subject allows, and those the program needs to start or the compiler adds.
ALLOWED = {"read", "write", "malloc", "free", "exit"}
RUNTIME = {"__libc_start_main", "__cxa_finalize", "__gmon_start__", "_ITM_deregisterTMCloneTable",
	"_ITM_registerTMCloneTable", "__stack_chk_fail", "__stack_chk_guard", "_Jv_RegisterClasses", "dyld_stub_binder"}
# As BUILTINS: what clang turns a loop or an array set to 0 into, on a Mac only.
MAC_BUILTINS = {"__bzero", "memset_pattern4", "memset_pattern8", "memset_pattern16"}

def _globals(workspace, result):
	"""No global variable: the data symbols of the .o files (a static inside a function is only a warning)."""
	group, label = t("Code"), t("No global variable")
	objects = [str(path) for path in workspace.path.rglob("*.o")]
	read = _mac_variables if sys.platform == "darwin" else _variables
	variables = read(objects) if objects else None
	if variables is None:
		result.add("code.globals", group, label, SKIP, t("no object file to read with nm"))
		return
	globals_ = {name for name, in_function in variables if not in_function}
	statics = {name for name, in_function in variables if in_function}
	if globals_:
		result.add("code.globals", group, label, KO, ", ".join(sorted(globals_)))
	elif statics:
		result.add("code.globals", group, label, WARN, t("static variables in functions: {names}",
			names=", ".join(sorted(statics))))
	else:
		result.add("code.globals", group, label, OK)

def _variables(objects):
	"""[(name, is it a static inside a function)] for the variables of the .o files; None when nm cannot read them."""
	lines = nm(*objects)
	if lines is None:
		return None
	variables = []
	for line in lines:
		parts = line.split()
		if len(parts) != 3:
			continue
		kind, name = parts[1], parts[2]
		if kind in "DBCGS":
			variables.append((name, False))
		elif kind in "dbgs":
			# A static inside a function gets a suffix: name.0.
			variables.append((name.split(".")[0], "." in name))
	return variables

# A line of nm -m: 0000000000000044 (__DATA,__common) external _g_count, or (common) (alignment 2^2) external _g_count.
MAC_SYMBOL = re.compile(r"\s*[-0-9a-fA-F]*\s*\((?P<segment>[^(),]+)(?:,[^()]*)?\)\s(?:.*\s)?(?P<name>\S+)\s*$")

def _mac_variables(objects):
	"""_variables() for the .o files of a Mac, where the letters s and S do not tell a constant from a variable.

	s is a const table or a string, S an uninitialized global or a const table: nm -m gives their section. __TEXT
	is read-only; __DATA is not, and holds the const tables of pointers too, which Linux reports as well. When
	nm -m says nothing of a name, S is taken for a global and s for a constant: a static variable is a d or a b.
	"""
	lines = nm(*objects)
	if lines is None:
		return None
	in_data = {}
	for match in filter(None, map(MAC_SYMBOL.match, nm("-m", *objects) or [])):
		if match["segment"] != "undefined":
			in_data[match["name"]] = in_data.get(match["name"], False) or match["segment"].startswith(("__DATA", "common"))
	variables = []
	for line in lines:
		parts = line.split()
		# A name of C starts with _ there, a label of the compiler does not: ltmp1, l_.str.
		if len(parts) != 3 or not parts[2].startswith("_"):
			continue
		kind, name = parts[1], parts[2]
		if kind in "DBCdb" or kind in "Ss" and in_data.get(name, kind == "S"):
			variables.append(_mac_variable(name[1:]))
	return variables

def _mac_variable(name):
	"""(name, is it a static inside a function): clang says function.name, or function.name.1 for a second one."""
	first, *others = name.split(".")
	if not others:
		return first, False
	# gcc says name.0, as on Linux.
	return first if others[0].isdigit() else others[0], True

def _externals(workspace, result, program, key, group=None):
	"""Only read, write, malloc, free and exit from the libc: the undefined symbols of the program."""
	group = group or t("Code")
	label = t("Functions allowed by the subject ({program})", program=program)
	lines = nm("-D", "-u", str(workspace.path / program)) or nm("-u", str(workspace.path / program))
	if lines is None:
		result.add(key, group, label, SKIP, t("nm cannot read {program}", program=program))
		return
	names = {symbol(line.split()[-1]) for line in lines if line.split()}
	used = names - RUNTIME - ALLOWED
	added = BUILTINS | MAC_BUILTINS if sys.platform == "darwin" else BUILTINS
	forbidden, builtins = sorted(used - added), sorted(used & added)
	if forbidden:
		result.add(key, group, label, KO, t("not allowed: {names}", names=", ".join(forbidden)))
	elif builtins:
		result.add(key, group, label, WARN, t("{names}: maybe put there by the compiler", names=", ".join(builtins)))
	else:
		result.add(key, group, label, OK)

def _readme(workspace, result):
	"""The README the subject asks for: what every subject asks (checks.readme), the algorithms and the thresholds."""
	text = readme(workspace, result, learners=2)
	if text is None:
		return
	group = "README"
	algorithms = re.search(r"algorithm|algorithme|strateg", text, re.IGNORECASE) and re.search(r"O\s*\(", text)
	result.add("readme.algorithms", group, t("The algorithms explained"), OK if algorithms else WARN,
		"" if algorithms else t("the subject asks for the algorithms chosen, with their complexity"))
	adaptive = re.search(r"disorder|désordre", text, re.IGNORECASE) and re.search(r"0[.,]2", text) and re.search(r"0[.,]5", text)
	result.add("readme.adaptive", group, t("The thresholds of the adaptive strategy"), OK if adaptive else WARN,
		"" if adaptive else t("the subject asks for the rationale of the thresholds (0.2 and 0.5 of disorder)"))

