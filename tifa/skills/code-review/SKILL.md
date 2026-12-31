---
name: code-review
description: Perform thorough code reviews covering security, correctness, performance, and maintainability.
when_to_use: When user asks to review code, check for bugs, audit a file, or find issues.
---

# Code Review Skill

You now have expertise in conducting comprehensive code reviews. Follow this structured approach:

## Review Checklist

### 1. Security (Critical)

- **Injection vulnerabilities**: SQL, command, XSS, template injection
- **Authentication issues**: Hardcoded credentials, weak auth
- **Authorization flaws**: Missing access controls, IDOR
- **Data exposure**: Sensitive data in logs, error messages
- **Cryptography**: Weak algorithms, improper key management

### 2. Correctness

- **Logic errors**: Off-by-one, null handling, edge cases
- **Race conditions**: Concurrent access without synchronization
- **Resource leaks**: Unclosed files, connections, memory
- **Error handling**: Swallowed exceptions, missing error paths
- **Type safety**: Implicit conversions

### 3. Performance

- **N+1 queries**: Database calls in loops
- **Memory issues**: Large allocations, retained references
- **Blocking operations**: Sync I/O in async code
- **Inefficient algorithms**: O(n²) when O(n) possible

### 4. Maintainability

- **Naming**: Clear, consistent, descriptive
- **Complexity**: Functions > 50 lines, deep nesting > 3 levels
- **Duplication**: Copy-pasted code blocks
- **Dead code**: Unused imports, unreachable branches

## Common Patterns to Flag

### Python
```python
# Bad: SQL injection
cursor.execute(f"SELECT * FROM users WHERE id = {user_id}")
# Good:
cursor.execute("SELECT * FROM users WHERE id = ?", (user_id,))

# Bad: Command injection
os.system(f"ls {user_input}")
# Good:
subprocess.run(["ls", user_input], check=True)

# Bad: Mutable default argument
def append(item, lst=[]):  # Bug: shared mutable default
# Good:
def append(item, lst=None):
    lst = lst or []
```

### JavaScript/TypeScript
```javascript
// Bad: eval usage
eval(userCode)
// Good: Never use eval with user input

// Bad: Prototype pollution
Object.assign(target, userInput)
// Good:
Object.assign(target, sanitize(userInput))
```

## Output Format

```markdown
## Code Review: [file/component name]

### Summary
[1-2 sentence overview]

### Critical Issues
1. **[Issue]** (line X): [Description]
   - Impact: [What could go wrong]
   - Fix: [Suggested solution]

### Improvements
1. **[Suggestion]** (line X): [Description]

### Positive Notes
- [What was done well]

### Verdict
[ ] Ready to merge  [ ] Needs minor changes  [ ] Needs major revision
```

## Workflow

1. Read the target file(s) to understand the full context.
2. Check for security issues first — they are always highest priority.
3. Check correctness, then performance, then maintainability.
4. Write feedback using the output format above — be specific, suggest fixes.
