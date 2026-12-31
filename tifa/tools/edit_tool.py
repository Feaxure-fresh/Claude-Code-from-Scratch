"""
edit_tool.py — Make an exact string replacement inside an existing file.

Reference: src/tools/FileEditTool/FileEditTool.ts

The reference FileEditTool uses a fuzzy differ, tracks edits for undo, and
renders a rich diff in the Ink UI.

Nano version: exact substring replacement with clear error messages when the
old_string is not found or is ambiguous (multiple matches).  The model must
have read the file first (via ReadTool) so it can supply the exact text.
"""

from __future__ import annotations

import os
from typing import Any


class _EditTool:
    """
    Replace the first (or all) occurrence(s) of old_string with new_string
    inside an existing file.

    Reference: src/tools/FileEditTool/FileEditTool.ts  call()
    The reference uses a single-occurrence contract: old_string must be unique
    unless replace_all is set.  We honour the same contract.
    """

    # ── Tool Protocol fields ──────────────────────────────────────────────────
    name: str = "Edit"

    description: str = (
        "Replace an exact string inside an existing file. "
        "old_string must match the file content exactly (including indentation and whitespace). "
        "If old_string appears more than once, set replace_all to true to replace every "
        "occurrence, or provide more surrounding context to make it unique. "
        "Read the file first with the Read tool to get the exact text. "
        "Prefer this tool over sed/awk in Bash."
    )

    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Absolute path to the file to edit.",
            },
            "old_string": {
                "type": "string",
                "description": (
                    "The exact text to find in the file. "
                    "Must match character-for-character including whitespace."
                ),
            },
            "new_string": {
                "type": "string",
                "description": "The replacement text.",
            },
            "replace_all": {
                "type": "boolean",
                "description": (
                    "If true, replace every occurrence of old_string. "
                    "Default: false (replace only one; fail if ambiguous)."
                ),
            },
        },
        "required": ["file_path", "old_string", "new_string"],
    }

    def call(self, input: dict[str, Any]) -> str:
        file_path:   str  = input["file_path"]
        old_string:  str  = input["old_string"]
        new_string:  str  = input["new_string"]
        replace_all: bool = bool(input.get("replace_all", False))

        if not os.path.isabs(file_path):
            file_path = os.path.abspath(file_path)

        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as fh:
                original = fh.read()
        except FileNotFoundError:
            return f"Error: file not found: {file_path}"
        except Exception as e:
            return f"Error reading file: {e}"

        count = original.count(old_string)
        if count == 0:
            # Help the model understand why it failed.
            return (
                f"Error: old_string not found in {file_path}. "
                "Make sure the text matches exactly (including indentation). "
                "Use the Read tool to check the current file content."
            )

        if count > 1 and not replace_all:
            return (
                f"Error: old_string appears {count} times in {file_path}. "
                "Add more surrounding context to make it unique, "
                "or set replace_all=true to replace every occurrence."
            )

        if replace_all:
            updated = original.replace(old_string, new_string)
            replaced_count = count
        else:
            updated = original.replace(old_string, new_string, 1)
            replaced_count = 1

        try:
            with open(file_path, "w", encoding="utf-8") as fh:
                fh.write(updated)
        except PermissionError:
            return f"Error: permission denied writing to {file_path}"
        except Exception as e:
            return f"Error writing file: {e}"

        noun = "occurrence" if replaced_count == 1 else "occurrences"
        return f"Replaced {replaced_count} {noun} in {file_path}"


# Singleton instance.
EditTool = _EditTool()
