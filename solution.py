import json

def solve(input_data):
    """
    This function calculates the length of the longest contiguous subarray 
    whose sum is divisible by k.

    Args:
    input_data (str): A JSON object with keys 'nums' (list of integers) and 'k' (positive integer).

    Returns:
    int: The maximum length of a contiguous subarray whose sum is divisible by k.
    """
    data = json.loads(input_data)
    nums = data['nums']
    k = data['k']

    if not nums:
        return 0

    prefix_sum = 0
    remainder_count = {0: -1}
    max_length = 0

    for i, num in enumerate(nums):
        prefix_sum += num
        remainder = prefix_sum % k

        if remainder in remainder_count:
            max_length = max(max_length, i - remainder_count[remainder])
        else:
            remainder_count[remainder] = i

    return max_length
