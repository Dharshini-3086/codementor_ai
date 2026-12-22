# Python: Functions

- **Language:** Python (`python`)
- **Topic Slug:** `functions`
- **Order:** 5 of 12
- **Difficulty:** beginner
- **Estimated Time:** 35 minutes
- **Prerequisites:** loops

## Overview
Parameters, return values, default arguments, scope, recursion, and lambdas.

## Teaching Strategy
1. Introduce **Functions** using an everyday analogy before syntax.
2. Walk through a minimal working **Python** example line by line.
3. Highlight the single most frequent mistake learners make in this topic.
4. Give a small hands-on exercise and offer progressive hints before revealing any solution.

## Core Example
```python
def calculate_area(width: float, height: float) -> float:
    return width * height
```
### Common Mistakes
- Forgetting `return` (returns `None` implicitly).
- Using mutable default arguments like `def f(items=[])` — use `None` instead.
- Confusing local vs global variable scope.

## Self-Check Questions
1. In your own words, what problem does **Functions** solve in Python?
2. What edge case or error should you watch out for when applying it?
3. How would you test that your solution handles unexpected input?
