def visible_pairs(heights):
    """
    Counts the number of visible pairs of towers in a list of tower heights.

    Args:
        heights (list): A list of integers representing tower heights from left to right.

    Returns:
        int: The number of visible pairs of towers.
    """
    count = 0
    for i in range(len(heights)):
        for j in range(i + 1, len(heights)):
            # Check if towers i and j can see each other
            if all(min(heights[i], heights[j]) >= heights[k] for k in range(i + 1, j)):
                count += 1
    return count
