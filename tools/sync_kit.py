#!/usr/bin/env python3
"""The kit of Pushterator, copied into Linerator or Printerator: the files the three testers share.

The kit is the files listed below: the same in the three testers, apart from
a few that hold the name of the tester and are renamed for each one (the
launcher, some tests, SECURITY.md). Pushterator is the reference: a kit file
is changed here, then copied into the others with this script, which writes
the target's KIT.sha256, the manifest tests/test_kit.py checks. Whatever
differs between the testers is in each one's own tester.py.

  tools/sync_kit.py --self
      after a change of a kit file in Pushterator: its own KIT.sha256.
  tools/sync_kit.py ../linerator
      the kit into a clone of Linerator (or Printerator), and its KIT.sha256.
  tools/sync_kit.py ../linerator --engine ../libfterator
      the same, with the engine of libfterator (engine/), recorded in a
      second section of KIT.sha256.

The kit files must be committed in Pushterator (and the engine files in
libfterator), so that the commit recorded holds them, and the target's must
have no change of their own. Nothing is committed: look at git diff in the
target, run its tests, then commit there. KIT.sha256 is in the format of
sha256sum: `sha256sum -c KIT.sha256` checks it too.
"""

import argparse
import ast
import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = "KIT.sha256"

# The kit, as paths of Pushterator ({package}: its package). Copied as they are:
COPIED = (
	"{package}/__main__.py",
	"{package}/i18n.py",
	"{package}/run.py",
	"{package}/find.py",
	"{package}/report.py",
	"{package}/checks.py",
	"{package}/cli/__init__.py",
	"{package}/cli/main.py",
	"{package}/cli/display.py",
	"{package}/cli/tui.py",
	"{package}/cli/tui.tcss",
	"{package}/locales/kit/fr.json",
	"tests/test_kit.py",
	"CODE_OF_CONDUCT.md",
	"LICENSE",
)
# Every file git tracks in these folders, copied as they are.
FOLDERS = ("vendor",)
# Renamed for each tester: the package, the name and the title of Pushterator become those of the target.
RENAMED = (
	"{name}",
	"tests/test_checks.py",
	"tests/test_launcher.py",
	"tests/test_locales.py",
	"SECURITY.md",
)
# The engine of libfterator that Linerator and Printerator build their test program with, copied as it is.
ENGINE = ("engine/alloc.c", "engine/guard.c", "engine/lft_internal.h")

KIT_HEADER = "# kit of pushterator"
ENGINE_HEADER = "# engine of libfterator"

class Refused(Exception):
	"""The sync cannot run: why, in a sentence."""

def git(root, *args):
	done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
	if done.returncode != 0:
		raise Refused(f"git {' '.join(args)} fails in {root}: {done.stderr.strip()}")
	return done.stdout

def names(root):
	"""(package, name, title) of the tester at `root`: the folder that holds tester.py, its NAME and TITLE.

	They are read from its __init__.py with ast: nothing of the target is imported.
	"""
	packages = sorted(path.parent.name for path in Path(root).glob("*/tester.py"))
	if len(packages) != 1:
		raise Refused(f"{root} is not a tester: no single folder with a tester.py ({', '.join(packages) or 'none'})")
	package = packages[0]
	found = {}
	for node in ast.parse((Path(root) / package / "__init__.py").read_text(encoding="utf-8")).body:
		if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
				and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)):
			found[node.targets[0].id] = node.value.value
	if "NAME" not in found or "TITLE" not in found:
		raise Refused(f"{root}/{package}/__init__.py has no NAME and TITLE")
	return package, found["NAME"], found["TITLE"]

def kit(root):
	"""{path in Pushterator: renamed for each tester?}, every file of the kit."""
	package, name, _ = names(root)
	files = {path.format(package=package, name=name): False for path in COPIED}
	for folder in FOLDERS:
		files.update(dict.fromkeys(git(root, "ls-files", "-z", "--", folder).split("\0"), False))
	files.update({path.format(package=package, name=name): True for path in RENAMED})
	files.pop("", None)
	return dict(sorted(files.items()))

def renamer(source, target):
	"""A function that renames a text (or a path) of Pushterator for the tester `target`: (package, name, title)."""
	pairs = list(zip(source, target))

	def rename(text):
		for old, new in pairs:
			text = text.replace(old, new)
		return text

	return rename

def moved(path, source, target):
	"""Where the file `path` of Pushterator goes in the target: its package, and the launcher, renamed."""
	package, name, _ = source
	if path == name:
		return target[1]
	if path.startswith(package + "/"):
		return target[0] + path[len(package):]
	return path

def digest(path):
	return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def dirty(root, paths):
	"""The paths among `paths` that git sees changed, added or not tracked in `root`."""
	if not paths:
		return []
	entries = iter(git(root, "status", "--porcelain", "-z", "--untracked-files=all", "--", *paths).split("\0"))
	found = []
	for entry in entries:
		if len(entry) > 3:
			found.append(entry[3:])
			if "R" in entry[:2] or "C" in entry[:2]:
				# A rename or a copy: the path it came from follows.
				next(entries, None)
	return found

def read_manifest(path):
	"""{"kit": (header, [(hash, path)]), "engine": (header, [(hash, path)])}: the sections of a KIT.sha256."""
	sections, current = {}, None
	try:
		lines = Path(path).read_text(encoding="utf-8").splitlines()
	except OSError:
		return sections
	for line in lines:
		if line.startswith(KIT_HEADER):
			current = sections.setdefault("kit", (line, []))
		elif line.startswith(ENGINE_HEADER):
			current = sections.setdefault("engine", (line, []))
		elif line.strip() and not line.startswith("#") and current is not None:
			value, _, file = line.partition("  ")
			current[1].append((value, file))
	return sections

def write_manifest(root, sections):
	lines = []
	for key in ("kit", "engine"):
		if key in sections:
			header, entries = sections[key]
			lines.append(header)
			lines += [f"{value}  {file}" for value, file in entries]
	(Path(root) / MANIFEST).write_text("\n".join(lines) + "\n", encoding="utf-8")

def sync_self(source=None):
	"""Pushterator's own KIT.sha256: the hash of each of its kit files as they are now."""
	source = source or ROOT
	files = kit(source)
	missing = [path for path in files if not (Path(source) / path).is_file()]
	if missing:
		raise Refused(f"kit files missing in {source}: {', '.join(missing)}")
	header = f"{KIT_HEADER}: the reference; after a change of a kit file, run tools/sync_kit.py --self"
	write_manifest(source, {"kit": (header, [(digest(Path(source) / path), path) for path in files])})
	return files

def sync(target, engine=None, source=None):
	"""The kit of `source` (Pushterator) into the tester at `target`, and the engine of `engine` (libfterator) if
	given; return the paths written in the target."""
	source, target = Path(source or ROOT).resolve(), Path(target).resolve()
	ours, theirs = names(source), names(target)
	if ours[1] == theirs[1]:
		raise Refused(f"{target} is {ours[2]} itself: run tools/sync_kit.py --self")
	files = kit(source)
	rename = renamer(ours, theirs)
	changed = dirty(source, list(files))
	if changed:
		raise Refused(f"kit files not committed in {source}: {', '.join(changed)}")
	clashes = [path for path, renamed in files.items() if renamed
		and any(word in (Path(source) / path).read_text(encoding="utf-8") for word in theirs)]
	if clashes:
		raise Refused(f"the names of {theirs[2]} ({', '.join(theirs)}) are already in {', '.join(clashes)}: "
			"renaming them would not be right")
	old = read_manifest(target / MANIFEST)
	dropped = [path for _, path in old.get("kit", ("", []))[1]]
	places = {path: moved(path, ours, theirs) for path in files}
	engine_files = list(ENGINE) if engine is not None else []
	changed = dirty(target, sorted(set(places.values()) | set(dropped) | set(engine_files) | {MANIFEST}))
	if changed:
		raise Refused(f"changes not committed in {target}: {', '.join(changed)}")
	if engine is not None:
		engine = Path(engine).resolve()
		changed = dirty(engine, engine_files)
		if changed:
			raise Refused(f"engine files not committed in {engine}: {', '.join(changed)}")
		missing = [path for path in engine_files if not (engine / path).is_file()]
		if missing:
			raise Refused(f"{engine} has no {', '.join(missing)}: is it libfterator?")
	written = []
	for path, renamed in files.items():
		data = (Path(source) / path).read_bytes()
		if renamed:
			data = rename(data.decode("utf-8")).encode("utf-8")
		place = target / places[path]
		place.parent.mkdir(parents=True, exist_ok=True)
		place.write_bytes(data)
		place.chmod((Path(source) / path).stat().st_mode & 0o777)
		written.append(places[path])
	for path in sorted(set(dropped) - set(written)):
		(target / path).unlink(missing_ok=True)
	sections = {"kit": (f"{KIT_HEADER} {git(source, 'rev-parse', 'HEAD').strip()}",
		[(digest(target / path), path) for path in sorted(written)])}
	if engine is not None:
		commit = git(engine, "rev-parse", "HEAD").strip()
		tag = subprocess.run(["git", "-C", str(engine), "describe", "--tags", "--exact-match", "HEAD"],
			capture_output=True, text=True).stdout.strip()
		for path in engine_files:
			(target / path).parent.mkdir(parents=True, exist_ok=True)
			(target / path).write_bytes((engine / path).read_bytes())
		written += engine_files
		sections["engine"] = (f"{ENGINE_HEADER} {commit}" + (f" ({tag})" if tag else ""),
			[(digest(target / path), path) for path in engine_files])
	elif "engine" in old:
		sections["engine"] = old["engine"]
	write_manifest(target, sections)
	return written

def main(argv=None):
	parser = argparse.ArgumentParser(prog="tools/sync_kit.py", description="Copy the kit of Pushterator into "
		"Linerator or Printerator, or write Pushterator's own KIT.sha256.")
	parser.add_argument("target", nargs="?", help="the clone of the tester to sync")
	parser.add_argument("--self", dest="itself", action="store_true", help="write Pushterator's own KIT.sha256")
	parser.add_argument("--engine", metavar="LIBFTERATOR", help="also copy the engine of this clone of libfterator")
	args = parser.parse_args(argv)
	if args.itself == bool(args.target) or (args.engine and args.itself):
		parser.error("give a target (with --engine if wanted), or --self")
	try:
		if args.itself:
			files = sync_self()
			print(f"{MANIFEST}: {len(files)} kit files")
		else:
			written = sync(args.target, args.engine)
			print(f"{len(written)} files written in {args.target}, and its {MANIFEST}: look at git diff, run its "
				"tests, then commit there.")
	except Refused as error:
		print(f"sync_kit: {error}", file=sys.stderr)
		return 1
	return 0

if __name__ == "__main__":
	sys.exit(main())
