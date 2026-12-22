# Python: Loops

- **Language:** Python (`python`)
- **Topic Slug:** `loops`
- **Order:** 4 of 12
- **Difficulty:** beginner
- **Estimated Time:** 35 minutes
- **Prerequisites:** conditionals

## Overview
for/while loops, range(), break, continue, loop patterns, and nested loops.

## Teaching Strategy
1. Introduce **Loops** using an everyday analogy before syntax.
2. Walk through a minimal working **Python** example line by line.
3. Highlight the single most frequent mistake learners make in this topic.
4. Give a small hands-on exercise and offer progressive hints before revealing any solution.

## Key Concept: Nested Loops
A nested loop puts one loop inside another. For every **single** step of the outer loop, the inner loop runs **completely** from start to finish.

```python
for row in range(1, 4):        # Outer loop: 3 rows
    line = ""
    for col in range(1, row + 1):  # Inner loop: depends on row
        line += f"{col} "
    print(line)
```

### Common Mistakes
1. **Off-by-one errors**: `range(1, 5)` stops at `4`, not `5`.
2. **Wrong inner bound**: Using `range(n)` when the pattern depends on `row`.
3. **Forgetting `break` scope**: `break` exits only the innermost loop.
4. **Resetting accumulators outside the outer loop**: If a variable tracks per-row totals, initialize it inside the outer loop.

### Line-by-Line Debugging Tip
Trace `(row, col)` in a small table for `N = 3` before writing code.

## Self-Check Questions
1. In your own words, what problem does **Loops** solve in Python?
2. What edge case or error should you watch out for when applying it?
3. How would you test that your solution handles unexpected input?
