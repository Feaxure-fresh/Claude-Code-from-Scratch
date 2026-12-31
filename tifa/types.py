"""
types.py — Core message and event types for tifa-code.

Reference: src/types/message.ts  (UserMessage, AssistantMessage, StreamEvent …)
           src/Tool.ts            (Tool<Input, Output>)

We use Python TypedDicts so the field names match the Anthropic API wire
format exactly (role, content, type, tool_use_id …).  This keeps the code
close to the reference and makes the API call straightforward.

The reference decorates messages with uuid, timestamp, isMeta, etc.  We
carry only the fields the API and query loop actually need.
"""

from __future__ import annotations

from typing import Any, Literal, Protocol, TypedDict, Union


# ---------------------------------------------------------------------------
# Content block types
# These mirror the Anthropic API's block types so we can pass them directly
# to client.messages.create(messages=...) without conversion.
# Reference: @anthropic-ai/sdk TextBlockParam, ToolResultBlockParam, etc.
# ---------------------------------------------------------------------------

class TextBlockParam(TypedDict):
    """Plain text content — used in UserMessage for the user's typed input."""
    type: Literal["text"]
    text: str


class ToolResultBlockParam(TypedDict, total=False):
    """
    Tool result — returned to the model after a tool executes.
    Reference: Anthropic.ToolResultBlockParam
    Field names must match the API spec exactly.
    """
    type: Literal["tool_result"]           # required
    tool_use_id: str                        # required — matches the tool_use block's id
    content: str                            # required for tifa (always a string)


class TextBlock(TypedDict):
    """Text content block in an AssistantMessage (already-complete, not a param)."""
    type: Literal["text"]
    text: str


class ToolUseBlock(TypedDict):
    """
    Tool-call block in an AssistantMessage.
    The model emits this when stop_reason == 'tool_use'.
    Reference: Anthropic.ToolUseBlock — id / name / input are the three fields
    the query loop reads to dispatch tool execution.
    """
    type: Literal["tool_use"]
    id: str           # unique per call, echoed back in ToolResultBlockParam
    name: str         # must match a Tool.name in the registry
    input: dict[str, Any]  # validated against Tool.input_schema


# ---------------------------------------------------------------------------
# Message types
# Reference: src/types/message.ts  UserMessage / AssistantMessage
# role values are the API wire strings ('user', 'assistant').
# ---------------------------------------------------------------------------

class UserMessage(TypedDict):
    role: Literal["user"]
    content: list[Union[TextBlockParam, ToolResultBlockParam]]


class AssistantMessage(TypedDict):
    role: Literal["assistant"]
    content: list[Union[TextBlock, ToolUseBlock]]


# Union of all message types stored in the conversation history.
# Reference: src/types/message.ts  Message = UserMessage | AssistantMessage | …
Message = Union[UserMessage, AssistantMessage]


# ---------------------------------------------------------------------------
# Query events yielded by query()
# Reference: src/types/message.ts  StreamEvent / RequestStartEvent
# The REPL consumes these to stream text and display tool results in real time.
# ---------------------------------------------------------------------------

class TextStreamEvent(TypedDict):
    """
    A text delta arriving mid-stream.
    Reference: StreamEvent { type: 'text'; text: string }
    """
    type: Literal["text"]
    text: str


class RequestStartEvent(TypedDict):
    """
    Fired once before each API call in the loop.
    Reference: RequestStartEvent { type: 'request_start' }
    """
    type: Literal["request_start"]


# Union of all events the query generator yields to the REPL.
# The REPL's event handler switches on .type / .role (same pattern as the
# reference's onQueryEvent() in REPL.tsx).
QueryEvent = Union[TextStreamEvent, RequestStartEvent, AssistantMessage, UserMessage]


# ---------------------------------------------------------------------------
# Tool interface
# Reference: src/Tool.ts  Tool<Input, Output>
#
# The full reference type has ~30 methods (React rendering, permissions,
# concurrency flags, Zod schema, etc.).  We carry only what the query loop
# uses: name, description, input_schema (for the API), and call().
# ---------------------------------------------------------------------------

class Tool(Protocol):
    """
    Minimal tool interface.
    Reference: src/Tool.ts  Tool<Input, Output>

    name         → Tool.name          (sent verbatim to the API)
    description  → Tool.description() (used in the API tool list)
    input_schema → Tool.inputJSONSchema (JSON Schema, not Zod)
    call()       → Tool.call(args, context, …) → Promise<ToolResult<Output>>
    """
    name: str
    description: str
    input_schema: dict[str, Any]   # JSON Schema object with type/properties/required

    def call(self, input: dict[str, Any]) -> str:
        """Execute the tool and return a plain-text result."""
        ...
