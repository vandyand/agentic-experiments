def solve(intervals):
    """
    Compute the maximum total weight obtainable by selecting a subset of non-overlapping intervals.

    Args:
    intervals (list): A list of intervals, where each interval is a 3-element list [start, end, weight] with integers.

    Returns:
    int: The maximum total weight obtainable by non-overlapping intervals.
    """
    if not intervals:
        return 0

    # Sort intervals based on their end points
    intervals.sort(key=lambda x: x[1])

    # Initialize a list to store the maximum total weight up to each interval
    max_weights = [0] * len(intervals)

    # The maximum total weight up to the first interval is the weight of the first interval
    max_weights[0] = intervals[0][2]

    # For each interval, find the maximum total weight up to the previous non-overlapping interval
    for i in range(1, len(intervals)):
        # Initialize the maximum total weight up to the current interval to be the weight of the current interval
        max_weights[i] = intervals[i][2]

        # Find the last non-overlapping interval
        for j in range(i - 1, -1, -1):
            if intervals[j][1] <= intervals[i][0]:
                # Update the maximum total weight up to the current interval
                max_weights[i] = max(max_weights[i], max_weights[j] + intervals[i][2])
                break

    # The maximum total weight is the maximum of the maximum total weights up to each interval
    return max(max_weights)
