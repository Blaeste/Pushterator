"""Running the program of the student: its output, its errors, a crash, a timeout, or too much output."""

import os
import selectors
import signal
import subprocess
import time
from dataclasses import dataclass

from pswap.i18n import t

# The most a run may print, its output and its errors together, in bytes: past it, the program is killed.
# The largest output of the suites is 112 KB (a selection sort on 500 numbers: 32576 operations); a bubble
# sort, n² operations on 500 numbers, prints about 1 MB, and valgrind stops its reports at 1000 errors.
# Reading the operations takes about 20 times their size: 80 MB at most a run, 8 runs at once.
MAX_OUTPUT = 4 << 20
# The most read or written at once.
CHUNK = 32768

@dataclass
class Run:
	"""What a run gave. signal: SIGSEGV... when it was killed; failed: why it could not start; too_long: when it
	printed more than its limit, that limit in bytes (it was killed there), else 0."""
	stdout: str = ""
	stderr: str = ""
	code: int = None
	signal: str = None
	timed_out: bool = False
	ms: int = 0
	failed: str = None
	too_long: int = 0

def run_program(program, args, stdin="", timeout=10, prefix=(), max_output=None):
	"""Run `program` with `args` (given as they are, no shell); `prefix` goes before it (valgrind).

	What it prints is read as it comes. Past `max_output` bytes (MAX_OUTPUT by default), its output and its
	errors together, or past `timeout` s, it is killed and its pipes are closed at once: a process it started
	that keeps them open cannot hold the tester, and one that keeps writing ends on SIGPIPE. It stays in the
	process group of the tester: what stops the tester (Ctrl-C, 42pal) stops it too.
	"""
	max_output = MAX_OUTPUT if max_output is None else max_output
	start = time.monotonic()
	deadline = start + timeout
	try:
		process = subprocess.Popen([*prefix, str(program), *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
			stderr=subprocess.PIPE)
	except OSError as error:
		return Run(failed=str(error))
	try:
		stdout, stderr, stop = _exchange(process, stdin.encode(), deadline, max_output)
		if stop is None:
			try:
				process.wait(max(0, deadline - time.monotonic()))
			except subprocess.TimeoutExpired:
				stop = "timeout"
	finally:
		if process.poll() is None:
			process.kill()
			process.wait()
		for pipe in (process.stdin, process.stdout, process.stderr):
			pipe.close()
	ms = int((time.monotonic() - start) * 1000)
	if stop == "too_long":
		return Run(_text(stdout), _text(stderr), too_long=max_output, ms=ms)
	if stop == "timeout":
		return Run(_text(stdout), _text(stderr), timed_out=True, ms=int(timeout * 1000))
	name = None
	if process.returncode < 0:
		try:
			name = signal.Signals(-process.returncode).name
		except ValueError:
			name = f"signal {-process.returncode}"
	return Run(_text(stdout), _text(stderr), process.returncode, name, ms=ms)

def _exchange(process, data, deadline, limit):
	"""Give `data` to the program, and read what it prints until both its outputs close: (stdout, stderr, stop).

	stop is None, or "timeout" past `deadline`, or "too_long" past `limit` bytes printed: then the program
	still runs.
	"""
	outputs = {process.stdout.fileno(): bytearray(), process.stderr.fileno(): bytearray()}
	printed, sent, data = 0, 0, memoryview(data)
	writing = process.stdin.fileno()
	with selectors.DefaultSelector() as selector:
		for fd in outputs:
			selector.register(fd, selectors.EVENT_READ)
		if data:
			os.set_blocking(writing, False)
			selector.register(writing, selectors.EVENT_WRITE)
		else:
			process.stdin.close()
		while selector.get_map():
			left = deadline - time.monotonic()
			if left <= 0:
				return (*outputs.values(), "timeout")
			for key, _ in selector.select(left):
				if key.fd == writing:
					try:
						sent += os.write(writing, data[sent:sent + CHUNK])
					except BlockingIOError:
						pass
					except BrokenPipeError:
						# It ended, or closed its input, before reading all of it.
						sent = len(data)
					if sent >= len(data):
						selector.unregister(writing)
						process.stdin.close()
					continue
				chunk = os.read(key.fd, min(CHUNK, limit - printed + 1))
				if not chunk:
					selector.unregister(key.fd)
					continue
				outputs[key.fd] += chunk
				printed += len(chunk)
				if printed > limit:
					return (*outputs.values(), "too_long")
	return (*outputs.values(), None)

def too_long_text(limit):
	"""Why a run that printed more than `limit` bytes was stopped."""
	if limit >= 1 << 20:
		size = t("{count} MB", count=f"{limit / (1 << 20):g}")
	else:
		size = t("{count} bytes", count=limit)
	return t("output over {size}, stopped", size=size)

def _text(data):
	return (data or b"").decode("utf-8", "replace")
