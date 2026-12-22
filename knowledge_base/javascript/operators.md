# JavaScript: Operators and Coercion

- **Language:** JavaScript (`javascript`)
- **Topic Slug:** `operators`
- **Order:** 2 of 12
- **Difficulty:** beginner
- **Estimated Time:** 25 minutes
- **Prerequisites:** variables-data-types

## Overview
Strict equality (===) vs loose (==), arithmetic, logical, nullish coalescing.

## Teaching Strategy
1. Introduce **Operators and Coercion** using an everyday analogy before syntax.
2. Walk through a minimal working **JavaScript** example line by line.
3. Highlight the single most frequent mistake learners make in this topic.
4. Give a small hands-on exercise and offer progressive hints before revealing any solution.

## Core Example
```javascript
5 == "5"    // true  (coerced — avoid!)
5 === "5"   // false (strict — always prefer!)
```
Also remember `??` (nullish coalescing) falls back only on `null` or `undefined`, unlike `||`.

## Self-Check Questions
1. In your own words, what problem does **Operators and Coercion** solve in JavaScript?
2. What edge case or error should you watch out for when applying it?
3. How would you test that your solution handles unexpected input?
