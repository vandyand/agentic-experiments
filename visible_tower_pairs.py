import json

def visible_pairs(input_data):
    """
    Counts the number of visible pairs of towers in a given list of tower heights.
    
    Args:
    input_data (str): A JSON array of integers representing tower heights in order.
    
    Returns:
    int: The number of visible pairs of towers.
    """
    # Load the input data from JSON
    heights = json.loads(input_data)
    
    # Initialize the count of visible pairs
    visible_count = 0
    
    # Iterate over each pair of towers
    for i in range(len(heights)):
        for j in range(i + 1, len(heights)):
            # Check if the towers can see each other
            if max(heights[i+1:j]) <= min(heights[i], heights[j]):
                visible_count += 1
                
    return visible_count

# Example usage
if __name__ == "__main__":
    test_cases = [
        ("[1, 2]", 1),
        ("[3, 3, 3]", 3),
        ("[2, 1, 2]", 3),
        ("[1, 2, 3]", 2),
        ("[5, 4, 3, 2, 1]", 4),
        ("[]", 0)
    ]
    
    for input_data, expected_output in test_cases:
        output = visible_pairs(input_data)
        print(f"Input: {input_data}, Expected output: {expected_output}, Actual output: {output}")
