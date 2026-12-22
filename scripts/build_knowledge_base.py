"""Generate structured Markdown knowledge base documents for RAG (5 languages x 12 topics)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.curriculum_data import LANGUAGES  # noqa: E402

KB_DIR = ROOT / "knowledge_base"

EXTRA_NOTES: dict[tuple[str, str], str] = {
    ("python", "loops"): """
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
""",
    ("python", "variables-data-types"): """
## Core Example
```python
name = "Asha"      # str
age = 20           # int
gpa = 3.85         # float
enrolled = True    # bool
```
Remember `input()` always returns `str` — cast with `int()` or `float()` before arithmetic.
""",
    ("python", "functions"): """
## Core Example
```python
def calculate_area(width: float, height: float) -> float:
    return width * height
```
### Common Mistakes
- Forgetting `return` (returns `None` implicitly).
- Using mutable default arguments like `def f(items=[])` — use `None` instead.
- Confusing local vs global variable scope.
""",
    ("python", "dictionaries"): """
## Core Example
```python
counts = {}
for word in ["loop", "var", "loop"]:
    counts[word] = counts.get(word, 0) + 1
```
Always prefer `.get(key, default)` when a key might not exist yet.
""",
    ("java", "loops"): """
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
""",
    ("java", "oop"): """
## Core Example
```java
public class Student {
    private String name;
    public Student(String name) { this.name = name; }
    public String getName() { return name; }
}
```
Use `private` fields with public getters/setters for encapsulation, and `.equals()` to compare Strings.
""",
    ("c", "pointers"): """
## Core Example
```c
int x = 42;
int *ptr = &x;  // address of x
*ptr = 99;      // dereference to modify x
```
Always initialize pointers (or set them to `NULL`) and never dereference a NULL or freed pointer.
""",
    ("cpp", "stl"): """
## Core Example
```cpp
#include <unordered_map>
#include <vector>
#include <algorithm>
std::unordered_map<std::string, int> freq;
freq["code"]++;
```
Prefer `std::vector` over raw arrays, `unordered_map` for O(1) average lookup, and `std::sort` for sorting.
""",
    ("javascript", "async-js"): """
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
""",
    ("javascript", "operators"): """
## Core Example
```javascript
5 == "5"    // true  (coerced — avoid!)
5 === "5"   // false (strict — always prefer!)
```
Also remember `??` (nullish coalescing) falls back only on `null` or `undefined`, unlike `||`.
""",
}


def build() -> int:
    count = 0
    for lang in LANGUAGES:
        l_slug = lang["slug"]
        l_name = lang["name"]
        l_dir = KB_DIR / l_slug
        l_dir.mkdir(parents=True, exist_ok=True)
        for idx, (t_slug, t_title, t_desc, t_diff, prereqs, est_min) in enumerate(lang["topics"], start=1):
            prereq_str = ", ".join(prereqs) if prereqs else "None (foundational topic)"
            extra = EXTRA_NOTES.get((l_slug, t_slug), "").strip()
            if not extra:
                extra = f"""
## Core Study Checklist
- Understand the syntax and mental model of **{t_title}** in **{l_name}**.
- Trace a small concrete example line by line before coding.
- Watch out for boundary cases, types, and runtime/compilation errors.
- Solve one beginner exercise without looking at the solution first, then test edge cases.

## Starter Reference
```{l_slug}
{lang["starter_code"].strip()}
```
"""
            doc = f"""# {l_name}: {t_title}

- **Language:** {l_name} (`{l_slug}`)
- **Topic Slug:** `{t_slug}`
- **Order:** {idx} of {len(lang["topics"])}
- **Difficulty:** {t_diff}
- **Estimated Time:** {est_min} minutes
- **Prerequisites:** {prereq_str}

## Overview
{t_desc}

## Teaching Strategy
1. Introduce **{t_title}** using an everyday analogy before syntax.
2. Walk through a minimal working **{l_name}** example line by line.
3. Highlight the single most frequent mistake learners make in this topic.
4. Give a small hands-on exercise and offer progressive hints before revealing any solution.

{extra}

## Self-Check Questions
1. In your own words, what problem does **{t_title}** solve in {l_name}?
2. What edge case or error should you watch out for when applying it?
3. How would you test that your solution handles unexpected input?
"""
            out_path = l_dir / f"{t_slug}.md"
            out_path.write_text(doc.strip() + "\n", encoding="utf-8")
            count += 1
    return count


if __name__ == "__main__":
    n = build()
    print(f"Generated {n} knowledge base documents in {KB_DIR}")
