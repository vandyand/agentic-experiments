def solve(intervals):
    """
    This function solves the Weighted Interval Scheduling problem.
    
    Parameters:
    intervals (list): A list of intervals, where each interval is a 3-element list [start, end, weight].
    
    Returns:
    int: The maximum total weight achievable with non-overlapping intervals.
    """
    
    # If the input list is empty, return 0
    if not intervals:
        return 0
    
    # Sort the intervals based on their end time
    intervals.sort(key=lambda x: x[1])
    
    # Initialize a list to store the maximum weight that can be achieved at each interval
    max_weights = [0] * len(intervals)
    
    # The maximum weight for the first interval is its own weight
    max_weights[0] = intervals[0][2]
    
    # For each interval, find the maximum weight that can be achieved by including or excluding it
    for i in range(1, len(intervals)):
        # Initialize the maximum weight for the current interval to be its own weight
        max_weights[i] = intervals[i][2]
        
        # Find the last non-overlapping interval
        for j in range(i-1, -1, -1):
            if intervals[j][1] <= intervals[i][0]:
                # Update the maximum weight for the current interval if including the last non-overlapping interval gives a higher weight
                max_weights[i] = max(max_weights[i], max_weights[j] + intervals[i][2])
                break
        
    # The maximum total weight is the maximum weight that can be achieved at any interval
    return max(max_weights)
