def max_weight_non_overlapping(intervals):
    """
    This function calculates the maximum total weight achievable by selecting a subset of pairwise non-overlapping intervals.

    Args:
        intervals (list): A list of triples [start, end, weight], where end > start and all values are integers.

    Returns:
        int: The maximum possible total weight achievable from a subset of non-overlapping intervals.
    """
    # If the input is empty, return 0
    if not intervals:
        return 0

    # Sort the intervals by their end time
    intervals.sort(key=lambda x: x[1])

    # Initialize a list to store the maximum weight that can be achieved at each interval
    max_weights = [0] * len(intervals)

    # The maximum weight that can be achieved at the first interval is the weight of the first interval
    max_weights[0] = intervals[0][2]

    # For each interval, calculate the maximum weight that can be achieved
    for i in range(1, len(intervals)):
        # Initialize the maximum weight that can be achieved at this interval to be the weight of this interval
        max_weights[i] = intervals[i][2]

        # For each previous interval, check if it is compatible with the current interval
        for j in range(i):
            # If the previous interval is compatible with the current interval, update the maximum weight
            if intervals[j][1] <= intervals[i][0]:
                max_weights[i] = max(max_weights[i], max_weights[j] + intervals[i][2])

    # Return the maximum weight that can be achieved
    return max(max_weights)
