# C++: STL Containers and Algorithms

- **Language:** C++ (`cpp`)
- **Topic Slug:** `stl`
- **Order:** 10 of 12
- **Difficulty:** intermediate
- **Estimated Time:** 40 minutes
- **Prerequisites:** vectors-arrays, strings

## Overview
map, unordered_map, set, stack, queue, sort, and comparators.

## Teaching Strategy
1. Introduce **STL Containers and Algorithms** using an everyday analogy before syntax.
2. Walk through a minimal working **C++** example line by line.
3. Highlight the single most frequent mistake learners make in this topic.
4. Give a small hands-on exercise and offer progressive hints before revealing any solution.

## Core Example
```cpp
#include <unordered_map>
#include <vector>
#include <algorithm>
std::unordered_map<std::string, int> freq;
freq["code"]++;
```
Prefer `std::vector` over raw arrays, `unordered_map` for O(1) average lookup, and `std::sort` for sorting.

## Self-Check Questions
1. In your own words, what problem does **STL Containers and Algorithms** solve in C++?
2. What edge case or error should you watch out for when applying it?
3. How would you test that your solution handles unexpected input?
