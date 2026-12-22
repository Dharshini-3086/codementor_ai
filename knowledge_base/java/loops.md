# Java: Loops

- **Language:** Java (`java`)
- **Topic Slug:** `loops`
- **Order:** 4 of 12
- **Difficulty:** beginner
- **Estimated Time:** 35 minutes
- **Prerequisites:** conditionals

## Overview
for, while, do-while, enhanced for-each, and nested loops.

## Teaching Strategy
1. Introduce **Loops** using an everyday analogy before syntax.
2. Walk through a minimal working **Java** example line by line.
3. Highlight the single most frequent mistake learners make in this topic.
4. Give a small hands-on exercise and offer progressive hints before revealing any solution.

## Core Example
```java
for (int i = 1; i <= 3; i++) {
    for (int j = 1; j <= i; j++) {
        System.out.print("* ");
    }
    System.out.println();
}
```
Notice the difference between `do-while` (runs at least once) and `while` (checks first).

## Self-Check Questions
1. In your own words, what problem does **Loops** solve in Java?
2. What edge case or error should you watch out for when applying it?
3. How would you test that your solution handles unexpected input?
