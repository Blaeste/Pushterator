"""Running the program of the student: its output, its errors, a crash or a timeout."""

import signal
import subprocess
import time
from dataclasses import dataclass

@dataclass
class Run:
	"""What a run gave. signal: SIGSEGV... when it was killed; failed: why it could not start."""
	stdout: str = ""
	stderr: str = ""
	code: int = None
	signal: str = None
	timed_out: bool = False
	ms: int = 0
	failed: str = None

def run_program(program, args, stdin="", timeout=10, prefix=()):
	"""Run `program` with `args` (given as they are, no shell); `prefix` goes before it (valgrind)."""
	start = time.monotonic()
	try:
		done = subprocess.run([*prefix, str(program), *args], input=stdin.encode(), capture_output=True,
			timeout=timeout)
	except subprocess.TimeoutExpired as expired:
		return Run(_text(expired.stdout), _text(expired.stderr), timed_out=True, ms=int(timeout * 1000))
	except OSError as error:
		return Run(failed=str(error))
	ms = int((time.monotonic() - start) * 1000)
	name = None
	if done.returncode < 0:
		try:
			name = signal.Signals(-done.returncode).name
		except ValueError:
			name = f"signal {-done.returncode}"
	return Run(_text(done.stdout), _text(done.stderr), done.returncode, name, ms=ms)

def _text(data):
	return (data or b"").decode("utf-8", "replace")
