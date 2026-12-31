"""
read_tool.py — Read a file from the local filesystem and return its contents.

Reference: src/tools/FileReadTool/FileReadTool.ts

The reference FileReadTool handles image files (base64), Jupyter notebooks,
PDFs, and line-range slicing with cat -n style line-number prefixes.

Nano version: text files only, with optional line-range slicing and
line-number prefixes so the model can reference exact line numbers when
calling EditTool later.
"""

from __future__ import annotations

import os
from typing import Any


class _ReadTool:
    """
    Read a file and return its text contents, optionally limited to a line range.

    Reference: src/tools/FileReadTool/FileReadTool.ts  call()
    """

    # ── Tool Protocol fields ──────────────────────────────────────────────────
    name: str = "Read"

    description: str = (
        "Read a file from the local filesystem. "
        "Returns the file contents with line numbers prefixed (format: 'N\\t<line>'). "
        "Use the offset and limit parameters to read a specific section of a large file. "
        "Prefer this tool over 'cat' or 'head' in Bash."
    )

    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Absolute path to the file to read.",
            },
            "offset": {
                "type": "integer",
                "description": "1-based line number to start reading from (default: 1).",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum number of lines to return (default: all).",
            },
        },
        "required": ["file_path"],
    }

    def call(self, input: dict[str, Any]) -> str:
        file_path: str = input["file_path"]
        offset: int    = max(1, int(input.get("offset", 1)))
        limit: int | None = input.get("limit")

        if not os.path.isabs(file_path):
            file_path = os.path.abspath(file_path)

        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as fh:
                all_lines = fh.readlines()
        except FileNotFoundError:
            return f"Error: file not found: {file_path}"
        except IsADirectoryError:
            return f"Error: '{file_path}' is a directory, not a file."
        except Exception as e:
            return f"Error reading file: {e}"

        # Slice to requested range (offset is 1-based).
        start = offset - 1                         # convert to 0-based
        end   = start + limit if limit else None
        lines = all_lines[start:end]

        if not lines:
            total = len(all_lines)
            return (
                f"(no lines in range offset={offset}, limit={limit}; "
                f"file has {total} line{'s' if total != 1 else ''})"
            )

        # Prefix each line with its 1-based line number, tab-separated.
        # Reference: FileReadTool returns "line_number\tcontent" format.
        numbered = "".join(
            f"{offset + i}\t{line}" for i, line in enumerate(lines)
        )
        return numbered


# Singleton instance.
ReadTool = _ReadTool()
