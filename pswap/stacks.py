"""The checker of Pushterator: the two stacks and the 11 operations of push_swap.

The output of push_swap is read line by line; the operations are replayed
on the numbers given, and the stacks must end with a sorted and b empty.
An operation that cannot do anything (sa with one number, pa with b empty)
does nothing, like the checker of 42.
"""

from collections import deque
from dataclasses import dataclass

OPERATIONS = ("sa", "sb", "ss", "pa", "pb", "ra", "rb", "rr", "rra", "rrb", "rrr")

def _swap(stack):
	if len(stack) >= 2:
		stack[0], stack[1] = stack[1], stack[0]

def _push(source, target):
	if source:
		target.appendleft(source.popleft())

def _rotate(stack):
	if len(stack) >= 2:
		stack.rotate(-1)

def _reverse_rotate(stack):
	if len(stack) >= 2:
		stack.rotate(1)

class Stacks:
	"""a (the numbers given, the first one on top) and b (empty at the start)."""

	def __init__(self, numbers):
		self.a = deque(numbers)
		self.b = deque()

	def apply(self, operation):
		a, b = self.a, self.b
		if operation in ("sa", "ss"):
			_swap(a)
		if operation in ("sb", "ss"):
			_swap(b)
		if operation == "pa":
			_push(b, a)
		if operation == "pb":
			_push(a, b)
		if operation in ("ra", "rr"):
			_rotate(a)
		if operation in ("rb", "rr"):
			_rotate(b)
		if operation in ("rra", "rrr"):
			_reverse_rotate(a)
		if operation in ("rrb", "rrr"):
			_reverse_rotate(b)

	@property
	def sorted(self):
		return not self.b and all(x < y for x, y in zip(self.a, list(self.a)[1:]))

def parse_operations(output):
	"""The operations of an output, and the first line that is not one as (number, text), or None.

	Each operation is alone on its line; the last newline may be missing.
	"""
	lines = output.split("\n")
	if lines and lines[-1] == "":
		lines.pop()
	operations = []
	for number, line in enumerate(lines, start=1):
		if line not in OPERATIONS:
			return operations, (number, line)
		operations.append(line)
	return operations, None

@dataclass
class Replay:
	"""How the stacks end after the operations."""
	sorted: bool
	count: int
	a: list
	b: list

def replay(numbers, operations):
	stacks = Stacks(numbers)
	for operation in operations:
		stacks.apply(operation)
	return Replay(stacks.sorted, len(operations), list(stacks.a), list(stacks.b))
