"""The push_swap projects of the student, found in the home folder: a Makefile that builds push_swap."""

import json
import tempfile
import unittest
from pathlib import Path

from pswap.find import iter_projects, last_project, looks_like_project, remember_project

class TestFind(unittest.TestCase):

	def setUp(self):
		folder = tempfile.TemporaryDirectory()
		self.addCleanup(folder.cleanup)
		self.home = Path(folder.name)

	def project(self, relative, makefile="NAME = push_swap\n"):
		path = self.home / relative
		path.mkdir(parents=True)
		(path / "Makefile").write_text(makefile)
		return path

	def test_a_makefile_that_builds_push_swap(self):
		self.assertTrue(looks_like_project(self.project("a")))
		self.assertFalse(looks_like_project(self.project("b", "NAME = libft.a\n")))
		self.assertFalse(looks_like_project(self.home))

	def test_the_nearest_first_and_not_in_hidden_folders(self):
		deep = self.project("42/common/push_swap")
		near = self.project("push_swap")
		self.project(".trash/push_swap")
		self.project("a/b/c/d/e/push_swap")
		self.assertEqual(list(iter_projects(self.home)), [near, deep])

	def test_the_last_project_is_kept_with_the_other_settings(self):
		settings = self.home / "settings.json"
		settings.write_text(json.dumps({"language": "fr"}))
		self.assertIsNone(last_project(settings))
		remember_project("/home/me/push_swap", settings)
		self.assertEqual(last_project(settings), "/home/me/push_swap")
		self.assertEqual(json.loads(settings.read_text())["language"], "fr")

if __name__ == "__main__":
	unittest.main()
