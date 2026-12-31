"""
query.py — The agentic loop for tifa-code.

Reference: src/query.ts  query() / queryLoop()

This module is provider-agnostic: it calls client.stream_api() and works
with normalised events regardless of whether the backend is OpenAI or
Anthropic.  The only provider-specific code lives in client.py.

Internal event types used:
  content_block_start  → new text or tool_use block beginning
  content_block_delta  → text_delta or input_json_delta within a block
  content_block_stop   → block complete
  message_delta        → stop_reason at message level

stop_reason values (normalised to Anthropic strings by client.py):
  'tool_use'   — model wants to call tools  → loop continues
  'end_turn'   — model is done             → loop stops
  'max_tokens' — token limit hit           → loop stops
"""

from __future__ import annotations

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Generator

from tifa.client import stream_api
from tifa.config import ACTIVE_MODEL
from tifa.constants import MAX_TURNS
from tifa.skill_loader import SKILL_LOADER
from tifa.tools import ALL_TOOLS, to_api_tools
from tifa.types import (
    AssistantMessage,
    Message,
    QueryEvent,
    RequestStartEvent,
    TextBlock,
    TextStreamEvent,
    ToolResultBlockParam,
    ToolUseBlock,
    UserMessage,
)


# ---------------------------------------------------------------------------
# System prompt
# Reference: src/constants/prompts.ts  getSystemPrompt()
#            src/context.ts            getSystemContext() / getUserContext()
# ---------------------------------------------------------------------------
def get_system_prompt(is_subagent: bool = False) -> str:
    """
    Build the system prompt.

    is_subagent=True is passed when query() is called by AgentTool to run a
    child agent.  The subagent variant replaces the Agent-tool guidance with a
    short note telling the model it is a sub-agent and must not try to spawn
    further sub-agents.

    Reference: src/constants/prompts.ts  getSessionSpecificGuidanceSection()
      — injects getAgentToolSection() only when AgentTool is in the tool pool.
      — fork children receive: "If you ARE the fork — execute directly; do not
        re-delegate."
    """
    cwd = os.getcwd()
    base = "\n".join([
        "You are Tifa-Code, a personal coding assistant running in the terminal.",
        f"Working directory: {cwd}",
        "",
        "You have access to tools. Use them when needed.",
        "Be concise. Prefer editing existing files over creating new ones.",
        "When you are done with a task, stop and wait for the next instruction.",
        "",
        "# Task Management",
        "Use the TodoWrite tool to track progress on any task with 3 or more distinct steps.",
        "Call TodoWrite BEFORE starting work to lay out the plan, then update after each step.",
        "",
        "Rules:",
        "- Keep exactly ONE task as in_progress at a time.",
        "- Mark a task completed immediately after you finish it.",
        "- Every item needs both 'content' (imperative, e.g. 'Write the function')",
        "  and 'activeForm' (present-continuous, e.g. 'Writing the function').",
        "- Pass the COMPLETE list on every TodoWrite call — it replaces the previous list.",
        "",
        "File tools:",
        "- Read: read a file (use offset/limit for large files).",
        "- Write: create or fully overwrite a file.",
        "- Edit: replace an exact substring inside an existing file (read first to get exact text).",
    ])

    # -------------------------------------------------------------------------
    # Layer 1 skill listing — thin metadata only, full body deferred to
    # load_skill tool calls (Layer 2).
    # Reference: src/tools/SkillTool/prompt.ts  getPrompt()
    #   Injected for parent agents only; subagents receive no skill listing
    #   because they are single-purpose and have no access to load_skill.
    # -------------------------------------------------------------------------
    if not is_subagent:
        skill_section = SKILL_LOADER.get_system_prompt_section()
        if skill_section:
            base += "\n\n" + skill_section

    if is_subagent:
        # Tell the subagent it is a child and must not try to spawn further agents.
        # Reference: forkSubagent.ts  "If you ARE the fork — execute directly;
        #   do not re-delegate."
        base += "\n\n".join([
            "",
            "# You are a sub-agent",
            "You have been spawned by a parent agent to complete one specific sub-task.",
            "- Complete the task directly with your available tools.",
            "- The Agent tool is NOT available to you — do not attempt to delegate further.",
            "- You have NO access to the parent agent's conversation history.",
            "  All context you need is in the prompt above.",
            "- When finished, write a concise summary of exactly what you did.",
        ])
    else:
        # Parent-agent guidance on when and how to use sub-agents.
        # Reference: src/constants/prompts.ts  getAgentToolSection()
        base += "\n\n".join([
            "",
            "# Sub-agent guidance",
            "- Use the Agent tool to delegate self-contained sub-tasks that would otherwise",
            "  produce large intermediate output filling your context window.",
            "- To run multiple independent sub-tasks concurrently, call the Agent tool",
            "  multiple times in the same response — they run in parallel and you receive",
            "  all results before proceeding.",
            "- Sub-agents share your filesystem but have NO access to your conversation",
            "  history.  Be explicit: include file paths, goals, and all needed context.",
            "- Do NOT assign overlapping file edits to concurrent sub-agents.",
            "- Do NOT use Agent for simple operations you can do in one direct tool call.",
            "- After a sub-agent returns, do NOT repeat work it already completed.",
        ])

    return base


# ---------------------------------------------------------------------------
# Helper: create a UserMessage
# Reference: src/utils/messages.ts  createUserMessage(content)
# ---------------------------------------------------------------------------
def create_user_message(content: list) -> UserMessage:
    return {"role": "user", "content": content}


# ---------------------------------------------------------------------------
# Helper: execute a single tool call.
# Extracted so ThreadPoolExecutor can submit it as a plain callable.
#
# Reference: src/services/tools/toolExecution.ts  runToolUse()
# ---------------------------------------------------------------------------
def _execute_tool(
    tool_use: ToolUseBlock,
    tools: list,
) -> tuple[str, str]:
    """
    Look up and call one tool.  Returns (tool_use_id, result_content).

    Never raises — errors are returned as a string so the API always receives
    a well-formed tool_result block.
    """
    tool = next((t for t in tools if t.name == tool_use["name"]), None)
    if tool is None:
        return tool_use["id"], f'Error: unknown tool "{tool_use["name"]}"'
    try:
        return tool_use["id"], tool.call(tool_use["input"])
    except Exception as exc:
        return tool_use["id"], f"Error: {exc}"


# ---------------------------------------------------------------------------
# query() — the public agentic loop entry point.
#
# Reference: src/query.ts  query(params) → AsyncGenerator<..., Terminal>
#
# Parameters
# ----------
# messages    : conversation history passed in from the REPL (or a parent
#               AgentTool call).
# tools       : tool list to use.  Defaults to ALL_TOOLS.  AgentTool passes
#               a filtered list (ALL_TOOLS minus AgentTool itself) so that
#               subagents cannot recursively spawn further agents.
# is_subagent : when True, the system prompt tells the model it is a child
#               agent and must not try to delegate work further.
#
# Yields (in order, per loop iteration):
#   RequestStartEvent   — before each API call
#   TextStreamEvent     — each text delta from the streaming response
#   AssistantMessage    — the complete assistant turn after streaming ends
#   UserMessage         — tool-result message appended after tool execution
#
# Returns when stop_reason != 'tool_use' or turn_count reaches MAX_TURNS.
# ---------------------------------------------------------------------------
def query(
    messages: list[Message],
    tools: list | None = None,
    is_subagent: bool = False,
) -> Generator[QueryEvent, None, None]:
    """
    Agentic loop generator.

    Reference: src/query.ts  async function* query(params) / queryLoop()

    Tool execution is parallelised with ThreadPoolExecutor when the model
    emits more than one tool_use block in a single turn.  This is what lets
    multiple concurrent AgentTool calls (sub-agents) run side-by-side while
    the parent generator blocks until all of them finish.

    Reference: src/services/tools/toolOrchestration.ts  runTools()
      The reference runs tools concurrently via Promise.all().
    """
    effective_tools = tools if tools is not None else ALL_TOOLS

    # Mutable conversation state for this query.
    # Reference: src/query.ts  let state: State = { messages: params.messages, … }
    history: list[Message] = list(messages)

    # turn_count mirrors the reference's state.turnCount
    turn_count: int = 0

    # -------------------------------------------------------------------------
    # Main agentic loop
    # Reference: src/query.ts  while (true) { … } in queryLoop()
    # -------------------------------------------------------------------------
    while turn_count < MAX_TURNS:
        turn_count += 1

        # Signal the start of an API request.
        # Reference: src/query.ts  yield { type: 'stream_request_start' }
        request_start: RequestStartEvent = {"type": "request_start"}
        yield request_start

        # ---------------------------------------------------------------------
        # Stream the API response and collect into a complete AssistantMessage.
        # Reference: src/services/api/claude.ts  queryModelWithStreaming()
        # ---------------------------------------------------------------------
        assistant_content: list[TextBlock | ToolUseBlock] = []

        current_text: str = ""
        current_tool_use: dict | None = None  # {id, name, partial_json}
        stop_reason: str | None = None

        for event in stream_api(
            messages=history,                       # type: ignore[arg-type]
            system=get_system_prompt(is_subagent),
            tools=to_api_tools(effective_tools),
        ):
            if event.type == "content_block_start":
                block = event.content_block
                if block.type == "text":
                    current_text = ""
                elif block.type == "tool_use":
                    current_tool_use = {
                        "id": block.id,
                        "name": block.name,
                        "partial_json": "",
                    }

            elif event.type == "content_block_delta":
                delta = event.delta
                if delta.type == "text_delta":
                    current_text += delta.text
                    text_event: TextStreamEvent = {
                        "type": "text",
                        "text": delta.text,
                    }
                    yield text_event

                elif delta.type == "input_json_delta" and current_tool_use is not None:
                    current_tool_use["partial_json"] += delta.partial_json

            elif event.type == "content_block_stop":
                if current_text:
                    text_block: TextBlock = {"type": "text", "text": current_text}
                    assistant_content.append(text_block)
                    current_text = ""
                elif current_tool_use is not None:
                    tool_use_block: ToolUseBlock = {
                        "type": "tool_use",
                        "id": current_tool_use["id"],
                        "name": current_tool_use["name"],
                        "input": json.loads(current_tool_use["partial_json"] or "{}"),
                    }
                    assistant_content.append(tool_use_block)
                    current_tool_use = None

            elif event.type == "message_delta":
                stop_reason = event.delta.stop_reason

        assistant_message: AssistantMessage = {
            "role": "assistant",
            "content": assistant_content,
        }
        history.append(assistant_message)
        yield assistant_message

        # ---------------------------------------------------------------------
        # Stop condition.
        # Reference: src/query.ts — loop breaks when stop_reason != 'tool_use'.
        # ---------------------------------------------------------------------
        if stop_reason != "tool_use":
            return

        # ---------------------------------------------------------------------
        # Tool execution — parallel when multiple tools are called in one turn.
        #
        # Reference: src/services/tools/toolOrchestration.ts  runTools()
        #   The reference runs all tool calls concurrently via Promise.all().
        #   We use ThreadPoolExecutor for the same effect in Python.
        #
        # Why this enables parallel sub-agents:
        #   When the model calls AgentTool twice in one turn, both calls land
        #   in tool_use_blocks here.  ThreadPoolExecutor submits both to
        #   separate threads; each thread runs AgentTool.call() → a full
        #   subagent query() loop.  The parent generator blocks in
        #   executor.__exit__ until BOTH threads finish, then collects both
        #   results and continues — satisfying the requirement that the parent
        #   always waits for all sub-agents before proceeding.
        # ---------------------------------------------------------------------
        tool_use_blocks: list[ToolUseBlock] = [
            b for b in assistant_content if b["type"] == "tool_use"
        ]

        tool_results: list[ToolResultBlockParam] = []

        # ---------------------------------------------------------------------
        # Parallelism safety rule:
        #   Only AgentTool calls are safe to run concurrently — each runs in
        #   its own isolated query() loop and touches different files.
        #   All other tools (Read, Edit, Write, Bash, …) are run serially
        #   to prevent race conditions such as Edit and Read hitting the same
        #   file at the same time.
        #
        # Partition the tool calls: Agent calls go into the parallel bucket,
        # everything else stays serial.  In practice the model almost never
        # mixes Agent calls with other tool calls in the same turn, but the
        # rule makes the behaviour safe regardless.
        # ---------------------------------------------------------------------
        agent_blocks = [tu for tu in tool_use_blocks if tu["name"] == "Agent"]
        other_blocks  = [tu for tu in tool_use_blocks if tu["name"] != "Agent"]

        id_to_result: dict[str, str] = {}

        # -- serial execution for non-Agent tools --
        for tu in other_blocks:
            tid, result_content = _execute_tool(tu, effective_tools)
            id_to_result[tid] = result_content

        # -- parallel execution for Agent tools only --
        if len(agent_blocks) == 1:
            tid, result_content = _execute_tool(agent_blocks[0], effective_tools)
            id_to_result[tid] = result_content
        elif len(agent_blocks) > 1:
            with ThreadPoolExecutor(max_workers=len(agent_blocks)) as executor:
                futures = {
                    executor.submit(_execute_tool, tu, effective_tools): tu["id"]
                    for tu in agent_blocks
                }
                for future in as_completed(futures):
                    tid, result_content = future.result()
                    id_to_result[tid] = result_content

        # Restore original order for the tool_result_message.
        for tu in tool_use_blocks:
            tool_results.append({
                "type": "tool_result",
                "tool_use_id": tu["id"],
                "content": id_to_result[tu["id"]],
            })

        # Wrap results in a UserMessage and append to history.
        # Reference: src/utils/messages.ts  createUserMessage({ content: toolResults })
        tool_result_message: UserMessage = create_user_message(tool_results)
        history.append(tool_result_message)
        yield tool_result_message

    # Reached MAX_TURNS without a clean stop.
    print(
        f"\n[tifa-code] Warning: reached MAX_TURNS ({MAX_TURNS}) without stopping.",
        file=sys.stderr,
    )
