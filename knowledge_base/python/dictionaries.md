# Python: Dictionaries

- **Language:** Python (`python`)
- **Topic Slug:** `dictionaries`
- **Order:** 8 of 12
- **Difficulty:** intermediate
- **Estimated Time:** 30 minutes
- **Prerequisites:** lists-arrays

## Overview
Key-value mapping, safe lookup with get(), iteration, and counting patterns.

## Teaching Strategy
1. Introduce **Dictionaries** using an everyday analogy before syntax.
2. Walk through a minimal working **Python** example line by line.
3. Highlight the single most frequent mistake learners make in this topic.
4. Give a small hands-on exercise and offer progressive hints before revealing any solution.

## Core Example
```python
counts = {}
for word in ["loop", "var", "loop"]:
    counts[word] = counts.get(word, 0) + 1
```
Always prefer `.get(key, default)` when a key might not exist yet.

## Self-Check Questions
1. In your own words, what problem does **Dictionaries** solve in Python?
2. What edge case or error should you watch out for when applying it?
3. How would you test that your solution handles unexpected input?
