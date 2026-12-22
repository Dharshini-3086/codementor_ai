# Java: Object-Oriented Programming

- **Language:** Java (`java`)
- **Topic Slug:** `oop`
- **Order:** 9 of 12
- **Difficulty:** intermediate
- **Estimated Time:** 50 minutes
- **Prerequisites:** methods, collections

## Overview
Classes, constructors, encapsulation, inheritance, interfaces, and polymorphism.

## Teaching Strategy
1. Introduce **Object-Oriented Programming** using an everyday analogy before syntax.
2. Walk through a minimal working **Java** example line by line.
3. Highlight the single most frequent mistake learners make in this topic.
4. Give a small hands-on exercise and offer progressive hints before revealing any solution.

## Core Example
```java
public class Student {
    private String name;
    public Student(String name) { this.name = name; }
    public String getName() { return name; }
}
```
Use `private` fields with public getters/setters for encapsulation, and `.equals()` to compare Strings.

## Self-Check Questions
1. In your own words, what problem does **Object-Oriented Programming** solve in Java?
2. What edge case or error should you watch out for when applying it?
3. How would you test that your solution handles unexpected input?
