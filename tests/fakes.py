"""Fake push_swap programs for the tests: naive sorts in Python, never a real solution.

make_push_swap(folder, mode) writes an executable that reads its arguments
like a C program would (a sign, digits, the range of an int, no duplicate),
then sorts with a selection sort: the smallest number rotated to the top
and pushed to b, the last three sorted by the shortest way, then all back.
It passes the small cases but gets no point in the benchmarks. A mode
breaks it in one way:

	good             as above
	error_on_stdout  writes Error on the standard output
	no_newline       writes Error without its newline
	crash            killed by SIGSEGV
	slow             sleeps 30 s
	garbage          writes an operation that does not exist
	unsorted         forgets the last operation
	chatty           prints sa sa on a sorted list, and with no argument
	accepts_all      no Error at all: what is not a number counts as 0
"""

import stat
from pathlib import Path

PROGRAM = r'''#!/usr/bin/env python3
import os
import sys
import time

MODE = %r
INT_MIN, INT_MAX = -2 ** 31, 2 ** 31 - 1

def fail():
	stream = sys.stdout if MODE == "error_on_stdout" else sys.stderr
	stream.write("Error" if MODE == "no_newline" else "Error\n")
	sys.exit(1)

if MODE == "crash":
	os.kill(os.getpid(), 11)
if MODE == "slow":
	time.sleep(30)
args = sys.argv[1:]
if not args:
	if MODE == "chatty":
		print("sa")
	sys.exit(0)
numbers = []
for arg in args:
	digits = arg[1:] if arg[:1] in ("+", "-") else arg
	if not digits.isdigit():
		if MODE != "accepts_all":
			fail()
		arg = "0"
	number = int(arg)
	if not INT_MIN <= number <= INT_MAX:
		fail()
	numbers.append(number)
if len(set(numbers)) != len(numbers) and MODE != "accepts_all":
	fail()

a, b, ops = list(numbers), [], []

def do(op):
	ops.append(op)
	if op == "sa":
		a[0], a[1] = a[1], a[0]
	elif op == "pb":
		b.insert(0, a.pop(0))
	elif op == "pa":
		a.insert(0, b.pop(0))
	elif op == "ra":
		a.append(a.pop(0))
	elif op == "rra":
		a.insert(0, a.pop())

def sort_three():
	"""The shortest way with sa, ra and rra (two operations at most)."""
	ways = [[], ["sa"], ["ra"], ["rra"], ["sa", "ra"], ["sa", "rra"], ["ra", "sa"], ["rra", "sa"]]
	for way in ways:
		test = list(a)
		for op in way:
			if op == "sa":
				test[0], test[1] = test[1], test[0]
			elif op == "ra":
				test.append(test.pop(0))
			else:
				test.insert(0, test.pop())
		if test == sorted(test):
			for op in way:
				do(op)
			return

if a != sorted(a):
	if len(a) == 2:
		do("sa")
	else:
		while len(a) > 3:
			place = a.index(min(a))
			while a.index(min(a)) != 0:
				do("ra" if place <= len(a) // 2 else "rra")
			do("pb")
		sort_three()
		while b:
			do("pa")
elif MODE == "chatty":
	ops = ["sa", "sa"]
if MODE == "garbage" and ops:
	ops.insert(1, "swap")
if MODE == "unsorted" and ops:
	ops.pop()
if ops:
	print("\n".join(ops))
'''

def make_push_swap(folder, mode="good", name="push_swap"):
	"""The fake push_swap in `folder`, broken as `mode` says; return its path."""
	path = Path(folder) / name
	path.write_text(PROGRAM % mode)
	path.chmod(path.stat().st_mode | stat.S_IXUSR)
	return path

CHECKER = r'''#!/usr/bin/env python3
import sys

MODE = %r
INT_MIN, INT_MAX = -2 ** 31, 2 ** 31 - 1
OPS = ("sa", "sb", "ss", "pa", "pb", "ra", "rb", "rr", "rra", "rrb", "rrr")

def fail():
	sys.stderr.write("Error\n")
	sys.exit(1)

args = sys.argv[1:]
if not args:
	sys.exit(0)
numbers = []
for arg in args:
	digits = arg[1:] if arg[:1] in ("+", "-") else arg
	if not digits.isdigit() or not INT_MIN <= int(arg) <= INT_MAX:
		fail()
	numbers.append(int(arg))
if len(set(numbers)) != len(numbers):
	fail()
a, b = list(numbers), []
for line in sys.stdin.read().splitlines():
	if line not in OPS:
		if MODE == "accepts_unknown":
			continue
		fail()
	if line in ("sa", "ss") and len(a) > 1:
		a[0], a[1] = a[1], a[0]
	if line in ("sb", "ss") and len(b) > 1:
		b[0], b[1] = b[1], b[0]
	if line == "pa" and b:
		a.insert(0, b.pop(0))
	if line == "pb" and a:
		b.insert(0, a.pop(0))
	if line in ("ra", "rr") and len(a) > 1:
		a.append(a.pop(0))
	if line in ("rb", "rr") and len(b) > 1:
		b.append(b.pop(0))
	if line in ("rra", "rrr") and len(a) > 1:
		a.insert(0, a.pop())
	if line in ("rrb", "rrr") and len(b) > 1:
		b.insert(0, b.pop())
ok = not b and a == sorted(a)
if MODE == "always_ok":
	ok = True
print("OK" if ok else "KO")
'''

def make_checker(folder, mode="good"):
	"""A fake checker in `folder`: good, always_ok, or accepts_unknown (no Error for a wrong instruction)."""
	path = Path(folder) / "checker"
	path.write_text(CHECKER % mode)
	path.chmod(path.stat().st_mode | stat.S_IXUSR)
	return path
