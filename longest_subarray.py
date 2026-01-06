def solve(input_data):
    """
    Returns the length of the longest contiguous subarray whose sum is divisible by k.
    
    Args:
    input_data (list): A list containing a list of integers and a positive integer k.
    
    Returns:
    int: The maximum length of a contiguous subarray whose sum is divisible by k.
    """
    nums, k = input_data
    prefix_sum = 0
    max_length = 0
    hashmap = {0: -1}  # Initialize hashmap with 0 sum at index -1
    
    for i, num in enumerate(nums):
        prefix_sum += num
        remainder = prefix_sum % k
        
        if remainder in hashmap:
            max_length = max(max_length, i - hashmap[remainder])
        else:
            hashmap[remainder] = i
    
    return max_length
