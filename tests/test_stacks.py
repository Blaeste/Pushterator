"""The checker of Pushterator: the 11 operations, the output of push_swap read, the stacks replayed."""

import unittest

from pswap.stacks import OPERATIONS, Stacks, parse_operations, replay

class TestTheOperations(unittest.TestCase):

	def stacks(self, a, b=()):
		stacks = Stacks(a)
		stacks.b.extend(b)
		return stacks

	def after(self, operation, a, b=()):
		stacks = self.stacks(a, b)
		stacks.apply(operation)
		return list(stacks.a), list(stacks.b)

	def test_the_eleven_operations(self):
		self.assertEqual(OPERATIONS, ("sa", "sb", "ss", "pa", "pb", "ra", "rb", "rr", "rra", "rrb", "rrr"))

	def test_swap(self):
		self.assertEqual(self.after("sa", [1, 2, 3]), ([2, 1, 3], []))
		self.assertEqual(self.after("sb", [1], [4, 5]), ([1], [5, 4]))
		self.assertEqual(self.after("ss", [1, 2], [4, 5]), ([2, 1], [5, 4]))

	def test_push(self):
		self.assertEqual(self.after("pb", [1, 2]), ([2], [1]))
		self.assertEqual(self.after("pa", [2], [1, 3]), ([1, 2], [3]))

	def test_rotate(self):
		self.assertEqual(self.after("ra", [1, 2, 3]), ([2, 3, 1], []))
		self.assertEqual(self.after("rb", [], [1, 2]), ([], [2, 1]))
		self.assertEqual(self.after("rr", [1, 2], [3, 4]), ([2, 1], [4, 3]))

	def test_reverse_rotate(self):
		self.assertEqual(self.after("rra", [1, 2, 3]), ([3, 1, 2], []))
		self.assertEqual(self.after("rrb", [], [1, 2, 3]), ([], [3, 1, 2]))
		self.assertEqual(self.after("rrr", [1, 2], [3, 4]), ([2, 1], [4, 3]))

	def test_nothing_happens_when_there_is_not_enough(self):
		"""sa with one number, pa with b empty...: nothing, like the checker of 42."""
		self.assertEqual(self.after("sa", [1]), ([1], []))
		self.assertEqual(self.after("pa", [1]), ([1], []))
		self.assertEqual(self.after("pb", []), ([], []))
		self.assertEqual(self.after("rra", [1]), ([1], []))

	def test_sorted_only_with_b_empty(self):
		self.assertTrue(self.stacks([1, 2, 3]).sorted)
		self.assertFalse(self.stacks([2, 1]).sorted)
		self.assertFalse(self.stacks([1, 2], [3]).sorted)

class TestTheOutput(unittest.TestCase):

	def test_one_operation_a_line(self):
		self.assertEqual(parse_operations("sa\npb\nrra\n"), (["sa", "pb", "rra"], None))

	def test_nothing_printed(self):
		self.assertEqual(parse_operations(""), ([], None))

	def test_the_last_newline_may_be_missing(self):
		self.assertEqual(parse_operations("sa\nra"), (["sa", "ra"], None))

	def test_an_unknown_operation_is_said_with_its_line(self):
		operations, error = parse_operations("sa\nswap\nra\n")
		self.assertEqual(operations, ["sa"])
		self.assertEqual(error, (2, "swap"))

	def test_spaces_and_empty_lines_are_not_operations(self):
		self.assertEqual(parse_operations("sa \n")[1], (1, "sa "))
		self.assertEqual(parse_operations("sa\n\nra\n")[1], (2, ""))

class TestReplay(unittest.TestCase):

	def test_sorted(self):
		result = replay([2, 1, 3], ["sa"])
		self.assertTrue(result.sorted)
		self.assertEqual(result.count, 1)

	def test_not_sorted_says_how_the_stacks_end(self):
		result = replay([3, 1, 2], ["pb"])
		self.assertFalse(result.sorted)
		self.assertEqual((result.a, result.b), ([1, 2], [3]))

if __name__ == "__main__":
	unittest.main()
