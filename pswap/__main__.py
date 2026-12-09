"""python3 -m pswap: what the ./pushterator launcher runs."""

import sys

def too_old_python(version):
	"""The line that says `version` (sys.version_info) is too old for Pushterator, or None from 3.10 on.

	On an older python3 (macOS's own is 3.9), Pushterator would end with a
	traceback (SyntaxError, ImportError) nobody can make sense of. Python
	compiles this whole file before the check runs: it must parse on 3.6
	(no walrus, no match, no f-string with =), and nothing but sys may be
	imported above the check (tests/test_launcher.py).
	"""
	if tuple(version[:2]) >= (3, 10):
		return None
	return "Pushterator needs Python 3.10 or newer; python3 here is %d.%d.%d." % tuple(version[:3])

if __name__ == "__main__":
	# First of all: the rest of Pushterator needs 3.10. In English: the
	# translations are not loaded yet. sys.exit prints the line on stderr,
	# with the code 1.
	if too_old_python(sys.version_info):
		sys.exit(too_old_python(sys.version_info))
	from pswap.cli.main import main
	sys.exit(main())
