"""
write_tool.py — Write (create or overwrite) a file on the local filesystem.

Reference: src/tools/FileWriteTool/FileWriteTool.ts

The reference FileWriteTool tracks written files for undo, shows a diff in
the Ink UI, and enforces permission checks.

Nano version: atomic write via a temp file + os.replace(), with automatic
parent-directory creation.  Returns a brief confirmation.
"""

from __future__ import annotations

import os
import tempfile
from typing import Any


class _WriteTool:
    """
    Write content to a file, creating parent directories as needed.

    Reference: src/tools/FileWriteTool/FileWriteTool.ts  call()
    """

    # ── Tool Protocol fields ──────────────────────────────────────────────────
    name: str = "Write"

    description: str = (
        "Write content to a file, creating it (and any missing parent directories) "
        "if it does not exist, or overwriting it entirely if it does. "
        "Use the Edit tool instead when you only need to change part of an existing file. "
        "Prefer this tool over shell redirection (echo > file) in Bash."
    )

    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "file_path": {
                "type": "string",
                "description": "Absolute path of the file to write.",
            },
            "content": {
                "type": "string",
                "description": "Full text content to write to the file.",
            },
        },
        "required": ["file_path", "content"],
    }

    def call(self, input: dict[str, Any]) -> str:
        file_path: str = input["file_path"]
        content: str   = input["content"]

        if not os.path.isabs(file_path):
            file_path = os.path.abspath(file_path)

        try:
            parent = os.path.dirname(file_path)
            if parent:
                os.makedirs(parent, exist_ok=True)

            # Atomic write: write to temp file in same directory, then rename.
            # This prevents a partial write from corrupting an existing file.
            dir_for_tmp = parent or "."
            fd, tmp_path = tempfile.mkstemp(dir=dir_for_tmp)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(content)
                os.replace(tmp_path, file_path)
            except Exception:
                # Clean up temp file on failure.
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise

            line_count = content.count("\n") + (1 if content and not content.endswith("\n") else 0)
            return f"Written {line_count} line(s) to {file_path}"

        except PermissionError:
            return f"Error: permission denied writing to {file_path}"
        except Exception as e:
            return f"Error writing file: {e}"


# Singleton instance.
WriteTool = _WriteTool()
