"""
client.py — Provider abstraction layer for tifa-code.

Reference: src/services/api/client.ts   getAnthropicClient()
           src/services/api/claude.ts   queryModelWithStreaming()
           AI_agent/main.py             build_llm()

This module is the only place that knows about OpenAI vs Anthropic.
query.py calls stream_api() and receives a normalised stream of events
using our internal types — the same types the Anthropic SDK would produce.

Why a separate module?
  The reference separates client construction (client.ts) from the actual
  API call (claude.ts).  We follow the same split so swapping providers
  later only touches this file.

Internal event model (matches the Anthropic SDK event names so the query
loop stays identical regardless of provider):
  content_block_start   → signals a new text or tool_use block
  content_block_delta   → carries text_delta or input_json_delta
  content_block_stop    → block is complete
  message_delta         → carries stop_reason at message level
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Generator

from tifa.config import (
    ACTIVE_MODEL,
    ANTHROPIC_API_KEY,
    ANTHROPIC_MODEL,
    LLM_PROVIDER,
    OPENAI_API_KEY,
    OPENAI_BASE_URL,
    OPENAI_MODEL,
)

# ---------------------------------------------------------------------------
# Normalised event types
# These mirror the Anthropic SDK's streaming event types exactly so that
# query.py can switch on event.type with the same strings as the reference.
# Reference: @anthropic-ai/sdk  MessageStreamEvent
# ---------------------------------------------------------------------------

@dataclass
class ContentBlockStart:
    """
    A new content block has started.
    content_block.type is either 'text' or 'tool_use'.
    Reference: Anthropic SDK  RawContentBlockStartEvent
    """
    type: str = "content_block_start"
    content_block: Any = None   # has .type, .id (tool_use only), .name (tool_use only)


@dataclass
class ContentBlockDelta:
    """
    A delta within a content block.
    delta.type is 'text_delta' or 'input_json_delta'.
    Reference: Anthropic SDK  RawContentBlockDeltaEvent
    """
    type: str = "content_block_delta"
    delta: Any = None   # has .type, .text (text_delta) or .partial_json (input_json_delta)


@dataclass
class ContentBlockStop:
    """The current content block is complete."""
    type: str = "content_block_stop"


@dataclass
class MessageDelta:
    """
    Message-level delta — carries stop_reason.
    Reference: Anthropic SDK  RawMessageDeltaEvent
    """
    type: str = "message_delta"
    delta: Any = None   # has .stop_reason


# Simple namespace objects used as .content_block / .delta attributes
@dataclass
class _TextBlock:
    type: str = "text"

@dataclass
class _ToolUseBlock:
    type: str = "tool_use"
    id: str = ""
    name: str = ""

@dataclass
class _TextDelta:
    type: str = "text_delta"
    text: str = ""

@dataclass
class _InputJsonDelta:
    type: str = "input_json_delta"
    partial_json: str = ""

@dataclass
class _StopDelta:
    stop_reason: str | None = None


# Type alias for the normalised event stream
NormalisedEvent = ContentBlockStart | ContentBlockDelta | ContentBlockStop | MessageDelta


# ---------------------------------------------------------------------------
# Public interface
# ---------------------------------------------------------------------------

def stream_api(
    messages: list[dict],
    system: str,
    tools: list[dict],
) -> Generator[NormalisedEvent, None, None]:
    """
    Call the configured LLM provider with streaming and yield normalised events.

    Reference: src/services/api/claude.ts  queryModelWithStreaming()
    The reference yields RawMessageStreamEvent objects from the Anthropic SDK.
    We yield our own normalised equivalents so query.py is provider-agnostic.

    Args:
        messages:  conversation history in Anthropic message format
                   [{"role": "user"|"assistant", "content": [...]}]
        system:    system prompt string
        tools:     list of tool dicts in Anthropic format
                   [{"name": ..., "description": ..., "input_schema": {...}}]
    """
    if LLM_PROVIDER == "anthropic":
        yield from _stream_anthropic(messages, system, tools)
    else:
        yield from _stream_openai(messages, system, tools)


# ---------------------------------------------------------------------------
# Anthropic backend
# ---------------------------------------------------------------------------

def _stream_anthropic(
    messages: list[dict],
    system: str,
    tools: list[dict],
) -> Generator[NormalisedEvent, None, None]:
    """
    Stream from the Anthropic API and yield normalised events.

    Reference: src/services/api/claude.ts  queryModel() / messages.stream()
    The Anthropic SDK already uses the same event names we normalise to,
    so this is mostly a pass-through.
    """
    import anthropic
    from tifa.constants import MAX_TOKENS

    anthro_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

    with anthro_client.messages.stream(
        model=ANTHROPIC_MODEL,
        max_tokens=MAX_TOKENS,
        system=system,
        tools=tools,          # type: ignore[arg-type]
        messages=messages,    # type: ignore[arg-type]
    ) as stream:
        for event in stream:
            if event.type == "content_block_start":
                block = event.content_block
                if block.type == "text":
                    yield ContentBlockStart(content_block=_TextBlock())
                elif block.type == "tool_use":
                    yield ContentBlockStart(
                        content_block=_ToolUseBlock(id=block.id, name=block.name)
                    )

            elif event.type == "content_block_delta":
                delta = event.delta
                if delta.type == "text_delta":
                    yield ContentBlockDelta(delta=_TextDelta(text=delta.text))
                elif delta.type == "input_json_delta":
                    yield ContentBlockDelta(
                        delta=_InputJsonDelta(partial_json=delta.partial_json)
                    )

            elif event.type == "content_block_stop":
                yield ContentBlockStop()

            elif event.type == "message_delta":
                yield MessageDelta(delta=_StopDelta(stop_reason=event.delta.stop_reason))


# ---------------------------------------------------------------------------
# OpenAI backend
# ---------------------------------------------------------------------------

def _convert_messages_to_openai(messages: list[dict]) -> list[dict]:
    """
    Convert Anthropic-format message history to OpenAI format.

    Anthropic assistant turns with tool_use blocks become assistant messages
    with a `tool_calls` field.  Anthropic user turns with tool_result blocks
    become one `role: "tool"` message per result (OpenAI's expected shape).
    """
    result: list[dict] = []
    for msg in messages:
        role = msg["role"]
        content = msg.get("content", [])

        if role == "assistant":
            text_parts: list[str] = []
            tool_calls: list[dict] = []
            for block in content:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text":
                    text_parts.append(block["text"])
                elif block.get("type") == "tool_use":
                    tool_calls.append({
                        "id": block["id"],
                        "type": "function",
                        "function": {
                            "name": block["name"],
                            "arguments": json.dumps(block.get("input", {})),
                        },
                    })
            oai_msg: dict = {"role": "assistant"}
            if text_parts:
                oai_msg["content"] = "\n".join(text_parts)
            if tool_calls:
                oai_msg["tool_calls"] = tool_calls
            result.append(oai_msg)

        elif role == "user":
            # tool_result blocks → individual role=tool messages
            if (
                isinstance(content, list)
                and content
                and isinstance(content[0], dict)
                and content[0].get("type") == "tool_result"
            ):
                for block in content:
                    result.append({
                        "role": "tool",
                        "tool_call_id": block["tool_use_id"],
                        "content": block.get("content", ""),
                    })
            else:
                # Regular user text message
                if isinstance(content, list):
                    text = "\n".join(
                        b.get("text", "")
                        for b in content
                        if isinstance(b, dict) and b.get("type") == "text"
                    )
                    result.append({"role": "user", "content": text})
                else:
                    result.append(msg)
        else:
            result.append(msg)

    return result


def _stream_openai(
    messages: list[dict],
    system: str,
    tools: list[dict],
) -> Generator[NormalisedEvent, None, None]:
    """
    Stream from the OpenAI-compatible API and translate to normalised events.

    Reference: AI_agent/main.py  build_llm() — ChatOpenAI with base_url / api_key.
    The OpenAI streaming event model is different from Anthropic's, so we
    translate chunk-by-chunk into our normalised event types.

    OpenAI streaming produces chunks with:
      chunk.choices[0].delta.content           — text token
      chunk.choices[0].delta.tool_calls        — tool call delta
      chunk.choices[0].finish_reason           — 'stop' | 'tool_calls' | None

    We translate these into the same content_block_start / content_block_delta /
    content_block_stop / message_delta sequence so query.py needs zero changes.

    OpenAI tool format (sent to API):
      {"type": "function", "function": {"name": ..., "description": ..., "parameters": ...}}
    We convert from our Anthropic-style tool dicts before the API call.
    """
    from openai import OpenAI
    from tifa.constants import MAX_TOKENS

    client_kwargs: dict[str, Any] = {"api_key": OPENAI_API_KEY}
    if OPENAI_BASE_URL and OPENAI_BASE_URL.lower() != "none":
        client_kwargs["base_url"] = OPENAI_BASE_URL

    oai_client = OpenAI(**client_kwargs)

    # Convert tools from Anthropic format → OpenAI function format.
    # Reference: the Anthropic format uses "input_schema"; OpenAI uses "parameters".
    oai_tools = [_anthropic_tool_to_openai(t) for t in tools]

    # Prepend the system prompt as a system message.
    # Reference: the Anthropic API has a top-level `system` param; OpenAI
    # uses a {"role": "system", "content": "..."} message at index 0.
    # Also convert Anthropic-format messages (tool_use / tool_result blocks)
    # to the OpenAI format (tool_calls on assistant, role=tool for results).
    oai_messages: list[dict] = [{"role": "system", "content": system}] + _convert_messages_to_openai(list(messages))

    stream = oai_client.chat.completions.create(
        model=OPENAI_MODEL,
        max_tokens=MAX_TOKENS,
        tools=oai_tools,             # type: ignore[arg-type]
        messages=oai_messages,       # type: ignore[arg-type]
        stream=True,
    )

    # ── Translate OpenAI chunks → normalised events ──────────────────────────
    #
    # OpenAI can interleave text content and tool_calls in the same response.
    # We process them in two passes:
    #   1. Text content → text block events
    #   2. Tool calls   → tool_use block events (one per tool call index)
    #
    # State machine:
    #   in_text_block    — True while streaming a text content block
    #   tool_accumulator — dict[index → {id, name, partial_json}]
    in_text_block: bool = False
    tool_accumulator: dict[int, dict[str, str]] = {}
    finish_reason: str | None = None

    for chunk in stream:
        choice = chunk.choices[0] if chunk.choices else None
        if choice is None:
            continue

        delta = choice.delta
        finish_reason = choice.finish_reason or finish_reason

        # -- text content token -----------------------------------------------
        if delta.content:
            if not in_text_block:
                yield ContentBlockStart(content_block=_TextBlock())
                in_text_block = True
            yield ContentBlockDelta(delta=_TextDelta(text=delta.content))

        # -- tool call delta --------------------------------------------------
        if delta.tool_calls:
            # Close any open text block first
            if in_text_block:
                yield ContentBlockStop()
                in_text_block = False

            for tc_delta in delta.tool_calls:
                idx: int = tc_delta.index

                if idx not in tool_accumulator:
                    # First chunk for this tool call — open a new tool_use block
                    tool_accumulator[idx] = {
                        "id": tc_delta.id or "",
                        "name": tc_delta.function.name or "" if tc_delta.function else "",
                        "partial_json": "",
                    }
                    yield ContentBlockStart(
                        content_block=_ToolUseBlock(
                            id=tool_accumulator[idx]["id"],
                            name=tool_accumulator[idx]["name"],
                        )
                    )

                # Accumulate function arguments JSON
                if tc_delta.function and tc_delta.function.arguments:
                    partial = tc_delta.function.arguments
                    tool_accumulator[idx]["partial_json"] += partial
                    yield ContentBlockDelta(
                        delta=_InputJsonDelta(partial_json=partial)
                    )

    # Close the last open text block (if any)
    if in_text_block:
        yield ContentBlockStop()

    # Close all open tool_use blocks
    for _ in tool_accumulator:
        yield ContentBlockStop()

    # Emit message_delta with stop_reason.
    # OpenAI uses 'tool_calls' where Anthropic uses 'tool_use'.
    # We translate so query.py can keep checking for 'tool_use' unchanged.
    normalised_stop: str | None
    if finish_reason == "tool_calls":
        normalised_stop = "tool_use"    # ← same string as Anthropic
    elif finish_reason == "stop":
        normalised_stop = "end_turn"    # ← same string as Anthropic
    else:
        normalised_stop = finish_reason

    yield MessageDelta(delta=_StopDelta(stop_reason=normalised_stop))


# ---------------------------------------------------------------------------
# Tool format conversion
# ---------------------------------------------------------------------------

def _anthropic_tool_to_openai(tool: dict[str, Any]) -> dict[str, Any]:
    """
    Convert an Anthropic-format tool dict to an OpenAI function tool dict.

    Anthropic format (what our Tool.input_schema produces):
      {"name": "Bash", "description": "...", "input_schema": {JSON Schema}}

    OpenAI format:
      {"type": "function", "function": {"name": "Bash", "description": "...", "parameters": {JSON Schema}}}

    Reference: the reference only targets Anthropic, so there is no equivalent.
    We implement this translation here to keep query.py provider-agnostic.
    """
    return {
        "type": "function",
        "function": {
            "name": tool["name"],
            "description": tool.get("description", ""),
            "parameters": tool.get("input_schema", {"type": "object", "properties": {}}),
        },
    }
