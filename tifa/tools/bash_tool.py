"""
bash_tool.py — Execute a shell command and return its output.

Reference: src/tools/BashTool/BashTool.tsx

The reference BashTool handles:
  - macOS sandbox execution
  - Background task promotion (>15 s commands move to background)
  - Image output detection (Kitty / iTerm2 terminal image protocol)
  - File history tracking for undo
  - Permission pattern matching ("git *", "npm run *")
  - Live progress streaming to the Ink UI

Nano version: subprocess.run with a timeout.  Returns stdout + stderr.
The call() signature satisfies our Tool protocol so the query loop treats
it identically to any future tool.
"""

from __future__ import annotations

import subprocess
from typing import Any

# ---------------------------------------------------------------------------
# Default timeout — mirrors the reference's getDefaultTimeoutMs() which
# returns 120_000 ms (2 minutes).
# Reference: src/tools/BashTool/prompt.ts  getDefaultTimeoutMs()
# ---------------------------------------------------------------------------
DEFAULT_TIMEOUT_S: int = 120


class _BashTool:
    """
    Concrete implementation of the Bash tool.

    We use a class so future additions (permission checking, progress
    callbacks, context access) can be added as methods without changing the
    Tool protocol or the registry.
    """

    # -- Tool protocol fields ------------------------------------------------
    name: str = "Bash"

    description: str = (
        "Execute a shell command in the current working directory and return "
        "its stdout and stderr. "
        "Use for running tests, installing packages, searching code, reading "
        "files with shell tools, and any other shell operation. "
        "If a command may run a long time, prefer commands that produce output "
        "early. Avoid commands that require interactive input."
    )

    # JSON Schema for the tool's input parameters.
    # Reference: src/tools/BashTool/BashTool.tsx  inputSchema (Zod → JSON Schema)
    # Field names (command, timeout) are identical to the reference.
    input_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "command": {
                "type": "string",
                "description": "The shell command to execute.",
            },
            "timeout": {
                "type": "number",
                "description": (
                    "Optional timeout in seconds (default 120). "
                    "Use for commands that may take longer than usual."
                ),
            },
        },
        "required": ["command"],
    }

    def call(self, input: dict[str, Any]) -> str:
        """
        Execute the command and return combined stdout + stderr as a string.

        Reference: src/tools/BashTool/BashTool.tsx  call(args, context, …)
        The reference calls exec() from utils/Shell.ts which wraps
        child_process.spawn.  We use subprocess.run for the equivalent.

        On non-zero exit we return the error output rather than raising, so
        the model can read the error and decide what to do next — same
        behaviour as the reference which returns a ToolResult even on failure.
        """
        command: str = input["command"]
        timeout_s: int = int(input.get("timeout", DEFAULT_TIMEOUT_S))

        try:
            result = subprocess.run(
                command,
                shell=True,
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
            # Combine stdout and stderr so the model sees all output.
            # Reference: the reference merges both streams via stdio config.
            parts: list[str] = []
            if result.stdout:
                parts.append(result.stdout)
            if result.stderr:
                parts.append(result.stderr)

            output = "\n".join(parts) if parts else "(no output)"

            if result.returncode != 0:
                return f"Exit code {result.returncode}:\n{output}"
            return output

        except subprocess.TimeoutExpired:
            return f"Error: command timed out after {timeout_s}s"
        except Exception as e:
            return f"Error: {e}"


# Singleton instance exported to the registry.
# Reference: src/tools/BashTool/BashTool.tsx  export const BashTool = buildTool(...)
BashTool = _BashTool()
