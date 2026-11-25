"""The disorder of the subject: the share of the pairs of numbers in the wrong order, from 0 to 1.

0 for a sorted stack, 1 for a reversed one, about 0.5 for a random one.
with_disorder makes a list of a given disorder, for the cases of the
adaptive strategy.
"""

def _inversions(numbers):
	"""The pairs in the wrong order, counted while merge sorting: O(n log n)."""
	if len(numbers) < 2:
		return list(numbers), 0
	middle = len(numbers) // 2
	left, count_left = _inversions(numbers[:middle])
	right, count_right = _inversions(numbers[middle:])
	merged, count = [], count_left + count_right
	i = j = 0
	while i < len(left) and j < len(right):
		if left[i] <= right[j]:
			merged.append(left[i])
			i += 1
		else:
			merged.append(right[j])
			count += len(left) - i
			j += 1
	merged += left[i:] + right[j:]
	return merged, count

def disorder(numbers):
	numbers = list(numbers)
	pairs = len(numbers) * (len(numbers) - 1) // 2
	return _inversions(numbers)[1] / pairs if pairs else 0.0

def with_disorder(rng, size, target, low=-100000, high=100000):
	"""`size` different numbers whose disorder is about `target`.

	From a sorted list, numbers close to each other are swapped until the
	disorder reaches the target; a random list for about 0.5, a reversed
	one for 1.
	"""
	numbers = sorted(rng.sample(range(low, high), size))
	pairs = size * (size - 1) // 2
	if target >= 0.97:
		return numbers[::-1]
	if 0.47 <= target <= 0.53:
		rng.shuffle(numbers)
		return numbers
	reverse = target > 0.5
	goal = round((1 - target if reverse else target) * pairs)
	window = max(2, size // 8)
	count = 0
	while count < goal:
		i = rng.randrange(size - 1)
		j = min(size - 1, i + rng.randint(1, window))
		x, y = numbers[i], numbers[j]
		# What the swap changes: the pair itself, and each number between them with each of the two.
		between = numbers[i + 1:j]
		low_, high_ = min(x, y), max(x, y)
		inside = sum(1 for number in between if low_ < number < high_)
		delta = (1 + 2 * inside) * (1 if x < y else -1)
		if delta <= 0 or count + delta > goal + pairs * 0.01:
			continue
		numbers[i], numbers[j] = y, x
		count += delta
	return numbers[::-1] if reverse else numbers
