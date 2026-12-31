"""
agent_tool.py — Subagent tool for tifa-code.

Reference: src/tools/AgentTool/AgentTool.tsx
           src/constants/tools.ts  ALL_AGENT_DISALLOWED_TOOLS

Design (matches user requirement):
  - The parent agent blocks until ALL sub-agents finish.
  - Parallelism lives in query.py's ThreadPoolExecutor: when the model emits
    multiple AgentTool calls in one turn, query.py runs them concurrently.
  - AgentTool.call() itself is synchronous — it just runs a subagent query()
    loop to completion and returns the text summary.
  - The subagent's tool list excludes AgentTool to prevent recursive spawning.
    Reference: ALL_AGENT_DISALLOWED_TOOLS contains AGENT_TOOL_NAME by default.
"""

from __future__ import annotations

import sys
from typing import Any


class AgentTool:
    name = "Agent"
    description = (
        "Launch a sub-agent to complete a self-contained sub-task.\n"
        "The sub-agent starts with a fresh conversation (no access to your history) "
        "but shares the same filesystem.\n"
        "Only the final text summary is returned to you — intermediate tool calls "
        "are not visible in your context.\n\n"
        "To run multiple independent sub-tasks concurrently, call this tool multiple "
        "times in the same response. All sub-agents run in parallel and you receive "
        "all results before continuing.\n\n"
        "Use this for tasks that would produce large intermediate output filling "
        "your context. Do NOT use for simple single-step operations."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "prompt": {
                "type": "string",
                "description": (
                    "Complete task description for the sub-agent. "
                    "Be explicit — include file paths, goals, and all context needed. "
                    "The sub-agent has NO access to your conversation history."
                ),
            },
        },
        "required": ["prompt"],
    }

    def call(self, input: dict[str, Any]) -> str:
        """
        Run a subagent synchronously and return its text summary.

        This method is intentionally blocking. Parallelism between multiple
        concurrent Agent calls in the same turn is handled by query.py's
        ThreadPoolExecutor, which runs each tool.call() in a separate thread.

        Reference: AgentTool.tsx sync path — parent blocks in runAgent() until
        the child query loop completes, then reads the final text output.
        """
        prompt: str = input["prompt"]

        # ------------------------------------------------------------------
        # Fresh initial messages — the subagent knows nothing of the parent's
        # conversation history.
        # Reference: AgentTool.tsx  promptMessages = [createUserMessage(prompt)]
        # ------------------------------------------------------------------
        initial_messages: list = [
            {"role": "user", "content": [{"type": "text", "text": prompt}]}
        ]

        # ------------------------------------------------------------------
        # Build subagent tool list: strip AgentTool to prevent recursive
        # spawning.  Deferred import breaks the circular dependency
        # (tools/__init__.py → agent_tool.py → query.py → tools/__init__.py).
        #
        # Reference: src/constants/tools.ts:36-46
        #   ALL_AGENT_DISALLOWED_TOOLS contains AGENT_TOOL_NAME by default,
        #   so subagents never receive the AgentTool in their pool.
        # ------------------------------------------------------------------
        from tifa.tools import ALL_TOOLS  # deferred — avoids circular import
        subagent_tools = [t for t in ALL_TOOLS if t.name != "Agent"]

        # Brief progress hint so the terminal is not silently frozen.
        preview = prompt[:80].replace("\n", " ")
        ellipsis = "…" if len(prompt) > 80 else ""
        print(f"\n  [sub-agent] {preview}{ellipsis}", file=sys.stderr)

        # ------------------------------------------------------------------
        # Run the subagent's agentic loop.  query() is a generator; we consume
        # it fully here and collect only the streamed text blocks.
        # Deferred import for the same circular-import reason as above.
        # ------------------------------------------------------------------
        from tifa.query import query  # deferred

        text_parts: list[str] = []
        try:
            for event in query(
                messages=initial_messages,
                tools=subagent_tools,
                is_subagent=True,
            ):
                if isinstance(event, dict) and event.get("type") == "text":
                    text_parts.append(event["text"])
        except Exception as exc:
            return f"[Sub-agent error: {exc}]"

        summary = "".join(text_parts).strip()
        return summary or "[Sub-agent completed with no text output. Check filesystem for changes.]"
