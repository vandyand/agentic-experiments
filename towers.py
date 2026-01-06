def solve(heights):
    """
    Count the number of visible pairs of towers.

    Args:
    heights (list): A list of non-negative integers representing tower heights.

    Returns:
    int: The number of visible pairs of towers.
    """
    n = len(heights)
    count = 0
    for i in range(n):
        for j in range(i + 1, n):
            if all(heights[k] <= min(heights[i], heights[j]) for k in range(i + 1, j)):
                count += 1
    return count
