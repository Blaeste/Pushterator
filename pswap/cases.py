"""The cases Pushterator runs push_swap on, step by step.

The numbers come from a seed: the same seed gives the same cases, to run
one again. Each case says what is expected: Error, nothing at all, no
operation (already sorted), a sorted stack (within a limit for a few
numbers), points (the benchmarks), or nothing in particular (an undefined
case, shown but not counted).
"""

import random
from dataclasses import dataclass
from itertools import permutations

from pswap import scale
from pswap.stacks import Stacks

INT_MIN, INT_MAX = -2 ** 31, 2 ** 31 - 1

# What a case expects.
ERROR = "error"
NOTHING = "nothing"
NO_OPERATION = "no_operation"
SORT = "sort"
BENCH = "bench"
INFO = "info"
# The checker of the bonus: OK, KO, or OK/KO for what push_swap printed (PIPE).
CHECK_OK = "check_ok"
CHECK_KO = "check_ko"
PIPE = "pipe"
# Run under valgrind: no leak, no memory error.
LEAK = "leak"

STEPS = ("errors", "sorted", "small", "random", "bench", "checker", "leaks", "info")

@dataclass(frozen=True)
class Case:
	name: str
	args: tuple
	expects: str
	limit: int = None
	# What the program reads, and which program: push_swap or checker.
	stdin: str = ""
	program: str = "push_swap"

ERRORS = (
	("not_a_number", ("1", "abc", "3")),
	("digits_then_letters", ("1", "2x")),
	("only_a_sign", ("-",)),
	("decimal", ("1.5", "2")),
	("duplicate", ("1", "2", "1")),
	("duplicate_far", ("5", "-3", "8", "0", "-3")),
	("int_max_plus_one", ("2147483648",)),
	("int_min_minus_one", ("-2147483649",)),
	("huge", ("1", "99999999999999999999")),
)

# Not in the subject: what push_swap does is shown, never counted.
UNDEFINED = (
	("plus_sign", ("+5", "3")),
	("minus_zero_and_zero", ("-0", "0")),
	("empty_string", ("",)),
	("one_string", ("3 2 1",)),
	("space_in_a_number", (" 3", "1")),
	("leading_zeros", ("007", "3")),
)

RANDOM_SIZES = (6, 7, 8, 10, 15, 20, 30, 50)
BENCH_SIZES = (100, 500)

def build_cases(seed=42, runs=10):
	"""The cases of each step (a dict in the order of STEPS)."""
	rng = random.Random(seed)
	cases = {step: [] for step in STEPS}
	cases["errors"] = [Case(f"errors/{name}", args, ERROR) for name, args in ERRORS]
	cases["errors"].append(Case("errors/no_arguments", (), NOTHING))
	cases["sorted"] = [
		Case("sorted/one_number", ("42",), NO_OPERATION),
		Case("sorted/already_sorted", tuple(map(str, range(1, 6))), NO_OPERATION),
		Case("sorted/negatives", ("-3", "-2", "-1", "0"), NO_OPERATION),
		Case("sorted/int_limits", (str(INT_MIN), "0", str(INT_MAX)), NO_OPERATION),
		Case("sorted/hundred", tuple(map(str, sorted(rng.sample(range(-10000, 10000), 100)))), NO_OPERATION),
	]
	for size in (2, 3, 4, 5):
		values = sorted(rng.sample(range(-1000, 1000), size))
		for order in permutations(range(size)):
			args = tuple(str(values[rank]) for rank in order)
			name = f"size_{size}/" + "_".join(str(rank + 1) for rank in order)
			# The first permutation is the sorted one: no operation.
			expects = NO_OPERATION if list(order) == sorted(order) else SORT
			cases["small"].append(Case(name, args, expects, scale.LIMITS.get(size)))
	for size in RANDOM_SIZES:
		for run in (1, 2):
			args = tuple(map(str, rng.sample(range(-100000, 100000), size)))
			cases["random"].append(Case(f"random/size_{size}_{run}", args, SORT))
	for size in BENCH_SIZES:
		for run in range(1, runs + 1):
			args = tuple(map(str, rng.sample(range(INT_MIN, INT_MAX + 1), size)))
			cases["bench"].append(Case(f"bench_{size}/run_{run}", args, BENCH))
	cases["checker"] = _checker_cases(rng)
	five = tuple(map(str, rng.sample(range(-1000, 1000), 5)))
	hundred = tuple(map(str, rng.sample(range(-100000, 100000), 100)))
	cases["leaks"] = [Case(f"leaks/{name}", args, LEAK) for name, args in (
		("duplicate", ("1", "2", "1")), ("not_a_number", ("1", "x")), ("no_arguments", ()),
		("one_number", ("42",)), ("five", five), ("hundred", hundred))]
	cases["leaks"] += [Case("leaks/checker_ok", ("2", "1"), LEAK, stdin="sa\n", program="checker"),
		Case("leaks/checker_error", ("2", "1"), LEAK, stdin="swap\n", program="checker")]
	cases["info"] = [Case(f"info/{name}", args, INFO) for name, args in UNDEFINED]
	return cases

def _checker_cases(rng):
	def case(name, args, expects, stdin=""):
		return Case(f"checker/{name}", args, expects, stdin=stdin, program="checker")
	thirty = rng.sample(range(-1000, 1000), 30)
	return [
		case("ok", ("3", "2", "1"), CHECK_OK, "sa\nrra\n"),
		case("ko_not_sorted", ("3", "2", "1"), CHECK_KO, "sa\n"),
		case("ko_b_not_empty", ("1", "2", "3"), CHECK_KO, "pb\n"),
		case("ok_already_sorted", ("1", "2", "3"), CHECK_OK),
		case("ko_nothing_done", ("2", "1"), CHECK_KO),
		case("long_list", tuple(map(str, thirty)), CHECK_OK, "".join(op + "\n" for op in naive_operations(thirty))),
		case("unknown_instruction", ("2", "1"), ERROR, "sa\nswap\n"),
		case("instruction_with_a_space", ("2", "1"), ERROR, "sa \n"),
		case("not_a_number", ("1", "a"), ERROR),
		case("duplicate", ("1", "2", "1"), ERROR),
		case("no_arguments", (), NOTHING),
		case("with_push_swap_100", tuple(map(str, rng.sample(range(-100000, 100000), 100))), PIPE),
	]

def naive_operations(numbers):
	"""Operations that sort `numbers`: the smallest rotated to the top and pushed to b, then all back.

	A selection sort, slow on purpose: only to give the checker a long list.
	"""
	stacks, operations = Stacks(numbers), []

	def do(operation):
		stacks.apply(operation)
		operations.append(operation)

	while stacks.a:
		place = list(stacks.a).index(min(stacks.a))
		while stacks.a[0] != min(stacks.a):
			do("ra" if place <= len(stacks.a) // 2 else "rra")
		do("pb")
	while stacks.b:
		do("pa")
	return operations
