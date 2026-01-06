def solve(intervals):
    """
    Compute the maximum total weight obtainable by selecting a subset of non-overlapping intervals.

    Args:
    intervals (list): A list of intervals, where each interval is a 3-element list [start, end, weight].

    Returns:
    int: The maximum total weight obtainable by non-overlapping intervals.
    """
    if not intervals:
        return 0

    # Sort intervals based on their end points
    intervals.sort(key=lambda x: x[1])

    n = len(intervals)
    dp = [0] * n
    dp[0] = intervals[0][2]

    for i in range(1, n):
        # Initialize the maximum weight to be the weight of the current interval
        max_weight = intervals[i][2]
        # Find the last non-conflicting interval using binary search
        left, right = 0, i - 1
        while left <= right:
            mid = (left + right) // 2
            if intervals[mid][1] <= intervals[i][0]:
                # If the current interval does not conflict with the middle interval,
                # update the maximum weight and move the left pointer to the right
                max_weight = max(max_weight, dp[mid] + intervals[i][2])
                left = mid + 1
            else:
                # If the current interval conflicts with the middle interval,
                # move the right pointer to the left
                right = mid - 1
        dp[i] = max(max_weight, dp[i - 1])

    return dp[-1]
