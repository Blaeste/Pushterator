"""The limits of push_swap and the scale of its evaluation, in one place: they follow the subject."""

# The most operations allowed for a few numbers.
LIMITS = {2: 1, 3: 3, 5: 12}

# The scale of the benchmarks: under each number of operations, the points (out of 5).
SCALE = {
	100: ((700, 5), (900, 4), (1100, 3), (1300, 2), (1500, 1)),
	500: ((5500, 5), (7000, 4), (8500, 3), (10000, 2), (11500, 1)),
}

def points(size, count):
	"""The points of `count` operations for `size` numbers."""
	for limit, value in SCALE[size]:
		if count < limit:
			return value
	return 0

def needed(size, value):
	"""Under how many operations `value` points are given."""
	return next(limit for limit, points_ in SCALE[size] if points_ == value)
