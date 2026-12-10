"""tools/sync_kit.py: the kit of Pushterator copied into another tester, renamed where it must, and refused when unsafe.

Each test makes a small Pushterator, a small Linerator and a small
libfterator, each its own git repository, and a smaller kit list.
"""

import hashlib
import importlib.util
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("sync_kit", ROOT / "tools" / "sync_kit.py")
sync_kit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync_kit)

LAUNCHER = '#!/bin/sh\n# Launcher for Pushterator.\nexec python3 -m pswap "$@"\n'
SECURITY = "Only the latest tag of Pushterator is supported: what `./pushterator --version` prints.\n"

def git(folder, *args):
	return subprocess.run(["git", "-C", str(folder), "-c", "user.name=test", "-c", "user.email=test@example.invalid",
		"-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
		capture_output=True, text=True, check=True).stdout

def repository(folder, files):
	"""A git repository at `folder` with `files` ({path: text}; a path ending with * is executable), committed."""
	folder.mkdir()
	git(folder, "init", "-q")
	for path, text in files.items():
		write(folder, path.rstrip("*"), text, path.endswith("*"))
	git(folder, "add", "-A")
	git(folder, "commit", "-qm", "start")
	return folder

def write(folder, path, text, executable=False):
	place = folder / path
	place.parent.mkdir(parents=True, exist_ok=True)
	place.write_text(text, encoding="utf-8")
	if executable:
		place.chmod(0o755)

def sha(path):
	return hashlib.sha256(path.read_bytes()).hexdigest()

class SyncTestCase(unittest.TestCase):

	def setUp(self):
		tmp = tempfile.mkdtemp(prefix="sync-kit-")
		self.addCleanup(shutil.rmtree, tmp, True)
		self.tmp = Path(tmp)
		for name, value in (("COPIED", ("{package}/i18n.py", "{package}/cli/tui.tcss", "tests/test_kit.py")),
				("FOLDERS", ("vendor",)), ("RENAMED", ("{name}", "SECURITY.md"))):
			patcher = mock.patch.object(sync_kit, name, value)
			patcher.start()
			self.addCleanup(patcher.stop)
		self.source = repository(self.tmp / "pushterator", {
			"pswap/__init__.py": '__version__ = "1.0.0"\nNAME = "pushterator"\nTITLE = "Pushterator"\n',
			"pswap/tester.py": "PROJECT = 'push_swap'\n",
			"pswap/i18n.py": "# the same in every tester\n",
			"pswap/cli/tui.tcss": "Screen {}\n",
			"pswap/suite.py": "# Pushterator's own\n",
			"tests/test_kit.py": "# the test of the kit\n",
			"vendor/lib/one.py": "# a library\n",
			"vendor/README.md": "# vendor/\n",
			"pushterator*": LAUNCHER,
			"SECURITY.md": SECURITY,
		})
		self.target = repository(self.tmp / "linerator", {
			"liner/__init__.py": '__version__ = "2.0.0"\nNAME = "linerator"\nTITLE = "Linerator"\n',
			"liner/tester.py": "PROJECT = 'get_next_line'\n",
			"liner/i18n.py": "# an old copy\n",
			"liner/old.py": "# a kit file the kit dropped since\n",
			"liner/suite.py": "# Linerator's own\n",
			"KIT.sha256": "# kit of pushterator 0000\n" + "0" * 64 + "  liner/old.py\n",
		})
		self.engine = repository(self.tmp / "libfterator", {
			"engine/alloc.c": "/* alloc */\n",
			"engine/guard.c": "/* guard */\n",
			"engine/lft_internal.h": "/* internal */\n",
			"engine/runner.c": "/* not shared */\n",
		})

	def manifest(self, folder):
		return (folder / "KIT.sha256").read_text(encoding="utf-8")

class TestTheSync(SyncTestCase):

	def test_the_kit_copied_renamed_and_its_manifest(self):
		sync_kit.sync(self.target, source=self.source)
		for path, place in (("pswap/i18n.py", "liner/i18n.py"), ("pswap/cli/tui.tcss", "liner/cli/tui.tcss"),
				("tests/test_kit.py", "tests/test_kit.py"), ("vendor/lib/one.py", "vendor/lib/one.py")):
			self.assertEqual((self.target / place).read_bytes(), (self.source / path).read_bytes(), place)
		self.assertEqual((self.target / "linerator").read_text(), LAUNCHER.replace("Pushterator", "Linerator")
			.replace("pswap", "liner"))
		self.assertTrue((self.target / "linerator").stat().st_mode & 0o100)
		self.assertEqual((self.target / "SECURITY.md").read_text(),
			"Only the latest tag of Linerator is supported: what `./linerator --version` prints.\n")
		# The tester's own files stay; a file of the old kit the kit dropped goes.
		self.assertEqual((self.target / "liner/suite.py").read_text(), "# Linerator's own\n")
		self.assertFalse((self.target / "liner/old.py").exists())
		self.assertFalse((self.target / "suite.py").exists())
		lines = self.manifest(self.target).splitlines()
		self.assertEqual(lines[0], "# kit of pushterator " + git(self.source, "rev-parse", "HEAD").strip())
		self.assertEqual([line.split("  ")[1] for line in lines[1:]], ["SECURITY.md", "liner/cli/tui.tcss",
			"liner/i18n.py", "linerator", "tests/test_kit.py", "vendor/README.md", "vendor/lib/one.py"])
		for line in lines[1:]:
			value, path = line.split("  ")
			self.assertEqual(sha(self.target / path), value, path)

	@unittest.skipUnless(shutil.which("sha256sum"), "no sha256sum")
	def test_sha256sum_checks_the_manifest_too(self):
		sync_kit.sync(self.target, engine=self.engine, source=self.source)
		done = subprocess.run(["sha256sum", "-c", "--quiet", "KIT.sha256"], cwd=self.target, capture_output=True,
			text=True)
		self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

	def test_the_engine_of_libfterator(self):
		git(self.engine, "tag", "v9.9.9")
		sync_kit.sync(self.target, engine=self.engine, source=self.source)
		for path in ("engine/alloc.c", "engine/guard.c", "engine/lft_internal.h"):
			self.assertEqual((self.target / path).read_bytes(), (self.engine / path).read_bytes())
		self.assertFalse((self.target / "engine/runner.c").exists())
		commit = git(self.engine, "rev-parse", "HEAD").strip()
		self.assertIn(f"\n# engine of libfterator {commit} (v9.9.9)\n", self.manifest(self.target))
		# A later sync of the kit alone keeps the engine section.
		git(self.target, "add", "-A")
		git(self.target, "commit", "-qm", "synced")
		engine = self.manifest(self.target).split("# engine")[1]
		write(self.source, "pswap/i18n.py", "# changed\n")
		git(self.source, "commit", "-qam", "kit changed")
		sync_kit.sync(self.target, source=self.source)
		self.assertEqual(self.manifest(self.target).split("# engine")[1], engine)
		self.assertEqual((self.target / "liner/i18n.py").read_text(), "# changed\n")

	def test_the_manifest_of_pushterator_itself(self):
		sync_kit.sync_self(self.source)
		lines = self.manifest(self.source).splitlines()
		self.assertTrue(lines[0].startswith("# kit of pushterator: the reference"), lines[0])
		self.assertIn(f"{sha(self.source / 'pushterator')}  pushterator", lines)
		self.assertIn(f"{sha(self.source / 'pswap/i18n.py')}  pswap/i18n.py", lines)
		self.assertNotIn("pswap/suite.py", self.manifest(self.source))

class TestTheSyncRefuses(SyncTestCase):

	def assertRefused(self, words, **options):
		before = {path: path.read_bytes() for path in self.target.rglob("*") if path.is_file() and ".git" not in path.parts}
		with self.assertRaises(sync_kit.Refused) as caught:
			sync_kit.sync(self.target, source=self.source, **options)
		self.assertIn(words, str(caught.exception))
		after = {path: path.read_bytes() for path in self.target.rglob("*") if path.is_file() and ".git" not in path.parts}
		self.assertEqual(after, before, "the target was changed")

	def test_a_kit_file_changed_in_the_target(self):
		write(self.target, "liner/i18n.py", "# changed by hand\n")
		self.assertRefused("changes not committed in")

	def test_a_file_not_tracked_where_the_kit_goes(self):
		write(self.target, "vendor/lib/one.py", "# someone's\n")
		self.assertRefused("vendor/lib/one.py")

	def test_a_kit_file_not_committed_in_pushterator(self):
		write(self.source, "pswap/i18n.py", "# not committed\n")
		self.assertRefused("kit files not committed in")

	def test_an_engine_file_not_committed_in_libfterator(self):
		write(self.engine, "engine/guard.c", "/* not committed */\n")
		self.assertRefused("engine files not committed in", engine=self.engine)

	def test_the_names_of_the_target_already_in_a_file_to_rename(self):
		"""Renaming would make the names of Linerator ambiguous: refused, whichever name it is."""
		for text in ("like Linerator", "./linerator", "python3 -m liner"):
			with self.subTest(text=text):
				write(self.source, "SECURITY.md", SECURITY + text + "\n")
				git(self.source, "commit", "-qam", "clash")
				self.assertRefused("are already in SECURITY.md")
				write(self.source, "SECURITY.md", SECURITY)
				git(self.source, "commit", "-qam", "no clash")

	def test_pushterator_itself(self):
		with self.assertRaises(sync_kit.Refused) as caught:
			sync_kit.sync(self.source, source=self.source)
		self.assertIn("--self", str(caught.exception))

	def test_not_a_tester(self):
		with self.assertRaises(sync_kit.Refused) as caught:
			sync_kit.sync(self.engine, source=self.source)
		self.assertIn("is not a tester", str(caught.exception))

class TestTheCommandLine(SyncTestCase):

	def test_a_target_or_self(self):
		for argv in ([], ["--self", str(self.target)], ["--self", "--engine", str(self.engine)]):
			with self.subTest(argv=argv), self.assertRaises(SystemExit) as caught, mock.patch("sys.stderr"):
				sync_kit.main(argv)
			self.assertEqual(caught.exception.code, 2)

	def test_a_refusal_is_one_line_and_the_code_1(self):
		write(self.target, "liner/i18n.py", "# changed by hand\n")
		with mock.patch("sys.stderr") as stderr, mock.patch.object(sync_kit, "ROOT", self.source):
			code = sync_kit.main([str(self.target)])
		self.assertEqual(code, 1)
		self.assertIn("sync_kit: changes not committed in", "".join(call.args[0] for call in stderr.write.call_args_list))

if __name__ == "__main__":
	unittest.main()
