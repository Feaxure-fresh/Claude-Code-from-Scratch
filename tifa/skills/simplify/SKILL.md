---
name: simplify
description: Systematically improve code quality by reviewing for reuse, clarity, and efficiency — one lens at a time.
when_to_use: When user asks to simplify, clean up, refactor, or improve code quality.
---

# Simplify Skill

Improve the target code through three sequential review lenses. Complete each lens fully before moving to the next.

## Lens 1 — Code Reuse

Look for duplication and missed abstraction opportunities:

- **Copy-paste blocks**: 3+ lines repeated — extract a function or constant.
- **Reimplemented stdlib**: Code that duplicates built-in functions (e.g., manual `max`, `flatten`, `groupBy`).
- **Inline magic values**: Repeated literals — extract to named constants.
- **Similar conditionals**: Multiple `if/elif` branches doing the same shape of work — consider a dispatch table or data-driven approach.

Read the full file first. Then list every reuse opportunity you found. Apply only those with clear benefit (no speculative abstractions).

## Lens 2 — Code Quality

Look for clarity and correctness issues:

- **Unclear names**: Rename variables/functions to express intent (`data` → `user_records`).
- **Long functions**: Any function > 40 lines — consider splitting at natural boundaries.
- **Deep nesting**: > 3 levels — flatten with early returns or extracted helpers.
- **Mutable defaults**: Python `def f(x=[])` pattern.
- **Swallowed exceptions**: Bare `except: pass` or `except Exception: pass` with no logging.
- **Resource leaks**: Files/connections opened without `with` or explicit close.

After Lens 1 edits are applied, re-read the file and apply Lens 2 improvements.

## Lens 3 — Efficiency

Look for avoidable performance costs:

- **O(n²) loops**: Inner loop over the same collection — use a set/dict for O(1) lookup.
- **Redundant reads**: Same file or value loaded multiple times — cache it.
- **Repeated computation in loops**: Move invariant expressions outside the loop.
- **Unnecessary list construction**: List comprehension when a generator suffices; `list(map(...))` when a comprehension is clearer.

Apply Lens 3 after Lens 2. Only fix issues with clear, measurable impact — do not micro-optimize.

## Rules

- Read the file before making any edits.
- Complete each lens sequentially — do not interleave.
- Each edit must have a one-line reason: what was wrong and what was fixed.
- Do NOT add features, change behaviour, or add comments where none existed.
- Preserve the original style (spacing, naming convention, import order).

## Output

After all three lenses, produce a brief summary:

```
## Simplify Summary

### Lens 1 — Reuse
- [change]: [reason]

### Lens 2 — Quality
- [change]: [reason]

### Lens 3 — Efficiency
- [change]: [reason]

### Not changed
- [item]: [why it was left as-is]
```
