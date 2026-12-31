"""
todo_tool.py — Track multi-step task progress (TodoWrite, V1 style).

Reference: src/tools/TodoWriteTool/TodoWriteTool.ts
           src/utils/todo/types.ts

Nano version: stores the todo list in a module-level list (no file system,
no agent IDs, no verification nudge).  One call rewrites the entire list,
identical to the V1 reference approach.

The three status icons (⏺ / ✓ / □) mirror the reference's TaskListV2.tsx
rendering: in_progress → filled dot, completed → tick, pending → empty square.
"""

from __future__ import annotations

import sys
from typing import Any

# ── Global todo state (module-level, lives for the duration of the process) ──
# Reference: AppState.todos[sessionId] in the reference (in-memory per session).
_TODO_STORE: list[dict[str, str]] = []

# ANSI codes for terminal rendering — mirrors the reference's theme.ts colours.
_RESET  = "\x1b[0m"
_DIM    = "\x1b[2m"
_GREEN  = "\x1b[32m"
_YELLOW = "\x1b[33m"
_CYAN   = "\x1b[36m"
_BOLD   = "\x1b[1m"

_STATUS_ICON = {
    "in_progress": f"{_CYAN}⏺{_RESET}",
    "completed":   f"{_GREEN}✓{_RESET}",
    "pending":     f"{_DIM}□{_RESET}",
}


class _TodoWriteTool:
    """
    Rewrite the entire todo list in one atomic call.

    Reference: src/tools/TodoWriteTool/TodoWriteTool.ts
      call({ todos }, context) → updates AppState.todos[sessionId]

    Each item must have three fields:
      content    — imperative form, shown when pending/completed
                   e.g. "Fix authentication bug"
      activeForm — present-continuous form, shown when in_progress
                   e.g. "Fixing authentication bug"
      status     — "pending" | "in_progress" | "completed"
    """

    # ── Tool Protocol fields ──────────────────────────────────────────────────
    name: str = "TodoWrite"

    description: str = (
        "Update the todo list for the current session. "
        "Use proactively to track progress on complex multi-step tasks. "
        "Pass the COMPLETE updated list every call — this replaces the previous list. "
        "Keep exactly ONE task as in_progress at any time. "
        "Provide both content (imperative) and activeForm (present continuous) "
        "for each task, e.g. content='Run tests', activeForm='Running tests'."
    )

    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "todos": {
                "type": "array",
                "description": (
                    "The complete updated todo list. "
                    "Replaces the previous list entirely."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "content": {
                            "type": "string",
                            "description": (
                                "Imperative task description shown when "
                                "pending or completed, e.g. 'Run tests'."
                            ),
                        },
                        "activeForm": {
                            "type": "string",
                            "description": (
                                "Present-continuous form shown while "
                                "in_progress, e.g. 'Running tests'."
                            ),
                        },
                        "status": {
                            "type": "string",
                            "enum": ["pending", "in_progress", "completed"],
                        },
                    },
                    "required": ["content", "activeForm", "status"],
                },
            }
        },
        "required": ["todos"],
    }

    # ── Tool Protocol method ──────────────────────────────────────────────────
    def call(self, input: dict[str, Any]) -> str:
        global _TODO_STORE

        todos: list[dict[str, str]] = input.get("todos", [])

        # Validate each item
        valid_statuses = {"pending", "in_progress", "completed"}
        for item in todos:
            if item.get("status") not in valid_statuses:
                return (
                    f"Error: invalid status '{item.get('status')}'. "
                    "Must be pending, in_progress, or completed."
                )
            if not item.get("content", "").strip():
                return "Error: each todo item must have a non-empty 'content' field."
            if not item.get("activeForm", "").strip():
                return "Error: each todo item must have a non-empty 'activeForm' field."

        _TODO_STORE = list(todos)
        _render_todos(todos)

        return (
            "Todos updated successfully. "
            "Continue using TodoWrite to track your progress. "
            "Mark tasks completed immediately after finishing them. "
            "Keep exactly one task in_progress at all times."
        )


def _render_todos(todos: list[dict[str, str]]) -> None:
    """
    Print the current todo list to the terminal.

    Reference: src/components/TaskListV2.tsx — renders ⏺/✓/□ per task status.
    We print to stderr so it doesn't mix with the streamed assistant text on
    stdout and appears as a distinct visual block.
    """
    if not todos:
        return

    print(file=sys.stderr)  # blank separator line
    for item in todos:
        status = item.get("status", "pending")
        icon   = _STATUS_ICON.get(status, "?")
        # Show activeForm while in_progress; content otherwise.
        label  = (
            item.get("activeForm", item.get("content", ""))
            if status == "in_progress"
            else item.get("content", "")
        )
        print(f"  {icon} {label}", file=sys.stderr)
    print(file=sys.stderr)


def get_todos() -> list[dict[str, str]]:
    """Return the current todo list (read-only snapshot)."""
    return list(_TODO_STORE)


# Singleton instance exported to the registry.
# Reference: export const TodoWriteTool = buildTool(...)
TodoWriteTool = _TodoWriteTool()
