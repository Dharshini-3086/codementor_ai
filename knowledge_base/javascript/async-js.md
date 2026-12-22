# JavaScript: Asynchronous JavaScript

- **Language:** JavaScript (`javascript`)
- **Topic Slug:** `async-js`
- **Order:** 10 of 12
- **Difficulty:** intermediate
- **Estimated Time:** 45 minutes
- **Prerequisites:** functions, objects

## Overview
Event loop, Promises, async/await, and handling parallel async tasks.

## Teaching Strategy
1. Introduce **Asynchronous JavaScript** using an everyday analogy before syntax.
2. Walk through a minimal working **JavaScript** example line by line.
3. Highlight the single most frequent mistake learners make in this topic.
4. Give a small hands-on exercise and offer progressive hints before revealing any solution.

## Core Example
```javascript
async function fetchUser(id) {
  try {
    const res = await fetch(`/api/users/${id}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return await res.json();
  } catch (err) {
    console.error("Failed:", err.message);
  }
}
```
Always wrap `await` calls in `try/catch` and use `Promise.all` for independent concurrent tasks.

## Self-Check Questions
1. In your own words, what problem does **Asynchronous JavaScript** solve in JavaScript?
2. What edge case or error should you watch out for when applying it?
3. How would you test that your solution handles unexpected input?
