"""The benchmarks of the subject, in one place: they follow it.

For 100 and 500 random numbers, under each number of operations, the
level: excellent, good, or pass (the minimum to validate).
"""

LEVELS = {
	100: ((700, "excellent"), (1500, "good"), (2000, "pass")),
	500: ((5500, "excellent"), (8000, "good"), (12000, "pass")),
}
# From the best level to the lowest one.
ORDER = ("excellent", "good", "pass")

def level(size, count):
	"""The level of `count` operations for `size` numbers, or None (not validated)."""
	for limit, name in LEVELS[size]:
		if count < limit:
			return name
	return None

def needed(size, name):
	"""Under how many operations the level `name` is reached."""
	return next(limit for limit, level_ in LEVELS[size] if level_ == name)
