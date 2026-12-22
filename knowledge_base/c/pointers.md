# C: Pointers

- **Language:** C (`c`)
- **Topic Slug:** `pointers`
- **Order:** 8 of 12
- **Difficulty:** intermediate
- **Estimated Time:** 45 minutes
- **Prerequisites:** functions, arrays

## Overview
Addresses (&), dereferencing (*), pointer arithmetic, and pass-by-pointer.

## Teaching Strategy
1. Introduce **Pointers** using an everyday analogy before syntax.
2. Walk through a minimal working **C** example line by line.
3. Highlight the single most frequent mistake learners make in this topic.
4. Give a small hands-on exercise and offer progressive hints before revealing any solution.

## Core Example
```c
int x = 42;
int *ptr = &x;  // address of x
*ptr = 99;      // dereference to modify x
```
Always initialize pointers (or set them to `NULL`) and never dereference a NULL or freed pointer.

## Self-Check Questions
1. In your own words, what problem does **Pointers** solve in C?
2. What edge case or error should you watch out for when applying it?
3. How would you test that your solution handles unexpected input?
