"""The cases Pushterator runs push_swap on, step by step (subject version 1.2).

The numbers come from a seed: the same seed gives the same cases, to run
one again. Each case says what is expected: Error, nothing at all, no
operation (already sorted), a sorted stack, a level of the benchmark, the
report of --bench, or nothing in particular (an undefined case, shown but
not counted). The arguments of a case may start with a selector of the
subject (--simple, --medium, --complex, --adaptive) or --bench.
"""

import random
from dataclasses import dataclass
from itertools import permutations

from pswap.disorder import with_disorder
from pswap.stacks import Stacks

INT_MIN, INT_MAX = -2 ** 31, 2 ** 31 - 1

# What a case expects.
ERROR = "error"
NOTHING = "nothing"
NO_OPERATION = "no_operation"
SORT = "sort"
BENCH = "bench"
BENCH_MODE = "bench_mode"
INFO = "info"
# The checker of the bonus: OK, KO, or OK/KO for what push_swap printed (PIPE).
CHECK_OK = "check_ok"
CHECK_KO = "check_ko"
PIPE = "pipe"
# Run under valgrind: no leak, no memory error.
LEAK = "leak"

# complexity has no case: it is measured on the runs of the strategies.
STEPS = ("errors", "sorted", "small", "random", "strategies", "complexity", "bench", "bench_mode", "checker",
	"leaks", "info")
# The selectors of the subject, and the regimes of disorder of the adaptive strategy with the disorder their
# cases are made with: well inside each regime of the subject (see pswap.disorder), never on a threshold.
STRATEGIES = ("simple", "medium", "complex", "adaptive")
REGIMES = (("low", 0.1), ("medium", 0.35), ("high", 0.75))

@dataclass(frozen=True)
class Case:
	name: str
	args: tuple
	expects: str
	limit: int = None
	# What the program reads, and which program: push_swap or checker.
	stdin: str = ""
	program: str = "push_swap"
	# For the adaptive strategy in --bench: the regime its numbers are made in, low, medium or high. The class
	# expected comes from their disorder, measured (see pswap.suite).
	regime: str = None

	@property
	def numbers(self):
		"""The numbers of the arguments, without the selectors."""
		return [int(arg) for arg in self.args if not arg.startswith("--")]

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
	("selector_then_not_a_number", ("--adaptive", "0", "one", "2", "3")),
	("selector_then_duplicate", ("--simple", "3", "2", "3")),
)

# Not in the subject: what push_swap does is shown, never counted.
UNDEFINED = (
	("plus_sign", ("+5", "3")),
	("minus_zero_and_zero", ("-0", "0")),
	("empty_string", ("",)),
	("one_string", ("3 2 1",)),
	("space_in_a_number", (" 3", "1")),
	("leading_zeros", ("007", "3")),
	("unknown_selector", ("--fast", "2", "1")),
	("two_selectors", ("--simple", "--complex", "2", "1")),
	("selector_at_the_end", ("2", "1", "--simple")),
)

RANDOM_SIZES = (6, 7, 8, 10, 15, 20, 30, 50)
BENCH_SIZES = (100, 500)

def _strings(numbers):
	return tuple(map(str, numbers))

def build_cases(seed=42, runs=10):
	"""The cases of each step (a dict in the order of STEPS)."""
	rng = random.Random(seed)
	cases = {step: [] for step in STEPS}
	cases["errors"] = [Case(f"errors/{name}", args, ERROR) for name, args in ERRORS]
	cases["errors"].append(Case("errors/no_arguments", (), NOTHING))
	cases["sorted"] = [
		Case("sorted/one_number", ("42",), NO_OPERATION),
		Case("sorted/already_sorted", _strings(range(1, 6)), NO_OPERATION),
		Case("sorted/negatives", ("-3", "-2", "-1", "0"), NO_OPERATION),
		Case("sorted/int_limits", (str(INT_MIN), "0", str(INT_MAX)), NO_OPERATION),
		Case("sorted/hundred", _strings(sorted(rng.sample(range(-10000, 10000), 100))), NO_OPERATION),
	]
	for size in (2, 3, 4, 5):
		values = sorted(rng.sample(range(-1000, 1000), size))
		for order in permutations(range(size)):
			args = tuple(str(values[rank]) for rank in order)
			name = f"size_{size}/" + "_".join(str(rank + 1) for rank in order)
			# The first permutation is the sorted one: no operation.
			cases["small"].append(Case(name, args, NO_OPERATION if list(order) == sorted(order) else SORT))
	for size in RANDOM_SIZES:
		for run in (1, 2):
			cases["random"].append(Case(f"random/size_{size}_{run}", _strings(rng.sample(range(-100000, 100000), size)),
				SORT))
	cases["strategies"] = _strategy_cases(rng)
	for size in BENCH_SIZES:
		for run in range(1, runs + 1):
			cases["bench"].append(Case(f"bench_{size}/run_{run}", _strings(rng.sample(range(INT_MIN, INT_MAX + 1), size)),
				BENCH))
	cases["bench_mode"] = [
		Case("bench_mode/random_100", ("--bench", *_strings(rng.sample(range(-100000, 100000), 100))), BENCH_MODE),
		Case("bench_mode/sorted", ("--bench", "1", "2", "3", "4"), BENCH_MODE),
		Case("bench_mode/with_a_selector", ("--complex", "--bench", *_strings(rng.sample(range(-1000, 1000), 50))),
			BENCH_MODE),
	] + [Case(f"bench_mode/adaptive_{regime}", ("--adaptive", "--bench", *_strings(with_disorder(rng, 100, target))),
		BENCH_MODE, regime=regime) for regime, target in REGIMES]
	cases["checker"] = _checker_cases(rng)
	five = _strings(rng.sample(range(-1000, 1000), 5))
	hundred = _strings(rng.sample(range(-100000, 100000), 100))
	cases["leaks"] = [Case(f"leaks/{name}", args, LEAK) for name, args in (
		("duplicate", ("1", "2", "1")), ("not_a_number", ("1", "x")), ("no_arguments", ()),
		("one_number", ("42",)), ("five", five), ("hundred", hundred), ("bench_mode", ("--bench", *hundred)))]
	cases["leaks"] += [Case("leaks/checker_ok", ("2", "1"), LEAK, stdin="sa\n", program="checker"),
		Case("leaks/checker_error", ("2", "1"), LEAK, stdin="swap\n", program="checker")]
	cases["info"] = [Case(f"info/{name}", args, INFO) for name, args in UNDEFINED]
	return cases

def _strategy_cases(rng):
	"""Each selector on every kind of input: sorted, a few numbers, reversed, each regime of disorder, 100 and 500.

	The high disorder of 100 and 500 numbers measures the growth of the adaptive strategy: random numbers fall
	on either side of 0.5, where its class changes.
	"""
	targets = dict(REGIMES)
	inputs = [
		("sorted", _strings(range(1, 6)), NO_OPERATION),
		("three", _strings(rng.sample(range(-100, 100), 3)), SORT),
		("five", _strings(rng.sample(range(-100, 100), 5)), SORT),
		("reversed_10", _strings(range(10, 0, -1)), SORT),
		("low_disorder_100", _strings(with_disorder(rng, 100, targets["low"])), SORT),
		("medium_disorder_100", _strings(with_disorder(rng, 100, targets["medium"])), SORT),
		("high_disorder_100", _strings(with_disorder(rng, 100, targets["high"])), SORT),
		("random_100", _strings(rng.sample(range(-100000, 100000), 100)), SORT),
		("random_500", _strings(rng.sample(range(-100000, 100000), 500)), SORT),
		("high_disorder_500", _strings(with_disorder(rng, 500, targets["high"])), SORT),
	]
	return [Case(f"strategy_{strategy}/{name}", (f"--{strategy}", *args), expects)
		for strategy in STRATEGIES for name, args, expects in inputs]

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
		case("long_list", _strings(thirty), CHECK_OK, "".join(op + "\n" for op in naive_operations(thirty))),
		case("unknown_instruction", ("2", "1"), ERROR, "sa\nswap\n"),
		case("instruction_with_a_space", ("2", "1"), ERROR, "sa \n"),
		case("not_a_number", ("1", "a"), ERROR),
		case("duplicate", ("1", "2", "1"), ERROR),
		case("empty_string", ("", "1"), ERROR),
		case("no_arguments", (), NOTHING),
		case("with_push_swap_100", _strings(rng.sample(range(-100000, 100000), 100)), PIPE),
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
