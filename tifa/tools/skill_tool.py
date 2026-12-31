"""
skill_tool.py — LoadSkillTool for tifa-code.

Exposes a single tool `load_skill` that the model calls to retrieve the full
body of a named skill (Layer 2 of the two-layer skill injection pattern).

Reference: src/tools/SkillTool/SkillTool.ts
  — SkillTool receives the skill name, reads the SKILL.md body, and returns
    it as a tool_result so it lands in the conversation as a user message.
  — Inline mode: body is injected directly into the current context.
  — Fork mode (not implemented in tifa): body runs in an isolated sub-agent.

tifa-code uses inline mode only: the full body is returned as a tool_result
string and becomes part of the conversation history.
"""

from __future__ import annotations

from tifa.skill_loader import SKILL_LOADER
from tifa.types import Tool


class _LoadSkillTool:
    """
    Tool that returns the full SKILL.md body for a named skill.

    The model calls this after seeing the thin listing in the system prompt.
    The returned body (wrapped in <skill> tags) is appended to history as a
    tool_result, giving the model the full instructions for that skill.

    Reference: src/tools/SkillTool/SkillTool.ts  call(input, context)
    """

    name = "load_skill"
    description = (
        "Load the full instructions for a named skill. "
        "Call this BEFORE starting any task that matches a listed skill. "
        "The skill body will be injected into your context as a tool result."
    )
    input_schema = {
        "type": "object",
        "properties": {
            "name": {
                "type": "string",
                "description": "The skill name to load (e.g. 'code-review', 'simplify').",
            }
        },
        "required": ["name"],
    }

    def call(self, input: dict) -> str:  # noqa: A002
        name = input.get("name", "").strip()
        if not name:
            return "Error: 'name' parameter is required."
        return SKILL_LOADER.get_skill_body(name)


# Module-level instance — added to ALL_TOOLS in tools/__init__.py
LoadSkillTool: Tool = _LoadSkillTool()
