"""
tools/__init__.py — Tool registry for tifa-code.

Reference: src/tools.ts  getAllBaseTools() / assembleToolPool()

The reference assembles ~40 built-in tools, filters by permission context,
feature flags, and MCP server tools, then deduplicates.

Nano version: a flat list.  Add more Tool instances here as you build them.
The query loop and API call consume this list directly.
"""

from __future__ import annotations

from typing import Any

from tifa.tools.agent_tool import AgentTool
from tifa.tools.bash_tool import BashTool
from tifa.tools.edit_tool import EditTool
from tifa.tools.read_tool import ReadTool
from tifa.tools.skill_tool import LoadSkillTool
from tifa.tools.todo_tool import TodoWriteTool
from tifa.tools.write_tool import WriteTool
from tifa.types import Tool

# ---------------------------------------------------------------------------
# ALL_TOOLS — the complete tool registry for tifa-code.
# Reference: src/tools.ts  getAllBaseTools() → Tools
#
# AgentTool is included here so the parent agent can use it.
# AgentTool.call() itself filters it OUT when building the subagent's tool
# list, preventing recursive spawning.
# Reference: src/constants/tools.ts  ALL_AGENT_DISALLOWED_TOOLS contains
#   AGENT_TOOL_NAME — subagents never receive AgentTool in their pool.
# ---------------------------------------------------------------------------
ALL_TOOLS: list[Tool] = [BashTool, ReadTool, WriteTool, EditTool, TodoWriteTool, LoadSkillTool, AgentTool()]


def to_api_tools(tools: list[Tool]) -> list[dict[str, Any]]:
    """
    Convert our Tool list into the dict shape the Anthropic API expects.

    Reference: src/services/api/claude.ts — tool schema conversion before
    passing to anthropic.messages.create(tools=...).

    API wire format:
      { "name": "...", "description": "...", "input_schema": { ... } }

    Field names must match the API spec exactly so we don't diverge from
    the reference's behaviour.
    """
    return [
        {
            "name": t.name,
            "description": t.description,
            "input_schema": t.input_schema,
        }
        for t in tools
    ]
