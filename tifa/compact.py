"""
compact.py — Context compaction for tifa-code.

Reference: src/services/compact/ (Claude Code)
           learn-claude-code/agents/s06_context_compact.py

Three-layer design (nano version):

  Layer 1 — micro_compact  (client-side, two tool classes)
    Class A (Bash, Agent): replace old tool_result content with a placeholder.
    Class B (Write, Edit):  clear large tool_use.input fields (file content)
                            that are already committed to disk.
    PRESERVE (Read, LoadSkill, TodoWrite): never touch.

  Layer 2 — auto_compact  (triggered by repl.py when char count exceeds threshold)
    Calls compact_conversation() which saves transcript → LLM summary → replace.

  Layer 3 — /compact command  (manual, repl.py slash command)
    Also calls compact_conversation() directly, regardless of token count.

Key difference from Claude Code:
  - No API-side context_management (requires Anthropic API beta feature).
  - No sessionMemoryCompact (background extraction too complex for nano).
  - No forked agent for summary (direct API call, both providers supported).
  - No messagesToKeep (full replacement, simpler implementation).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from tifa.constants import (
    AUTO_COMPACT_THRESHOLD_CHARS,
    MICRO_COMPACT_KEEP_RECENT,
    POST_COMPACT_MAX_FILE_CHARS,
    POST_COMPACT_MAX_FILES,
    TRANSCRIPT_DIR,
)

# ---------------------------------------------------------------------------
# Tool classification
# Reference: src/services/compact/apiMicrocompact.ts
#   TOOLS_CLEARABLE_RESULTS  → Class A
#   TOOLS_CLEARABLE_USES     → Class B
# ---------------------------------------------------------------------------

# Class A: replace old tool_result.content with a short placeholder.
# These tools can produce large outputs (bash logs, sub-agent summaries) that
# are no longer needed once the model has processed them.
CLEARABLE_RESULT_TOOLS: frozenset[str] = frozenset({"Bash", "Agent"})

# Class B: clear large fields from tool_use.input (file content already on disk)
# and replace tool_result.content with a placeholder.
# Write.input["content"] and Edit.input["new_string"] can be thousands of chars.
CLEARABLE_INPUT_TOOLS: frozenset[str] = frozenset({"Write", "Edit"})

# These tools are reference material — clearing them would force costly re-reads.
PRESERVE_TOOLS: frozenset[str] = frozenset({"Read", "load_skill", "TodoWrite"})

# Large-field names to clear per Class B tool.
_CLEARABLE_FIELDS: dict[str, list[str]] = {
    "Write": ["content"],
    "Edit":  ["new_string", "old_string"],
}

# Minimum character length before a field is considered "large" and worth clearing.
_MIN_FIELD_LEN_TO_CLEAR: int = 200

# Summary token budget for the LLM call (in output tokens).
_SUMMARY_MAX_TOKENS: int = 2048

# Maximum characters of conversation text fed to the summariser.
_SUMMARY_MAX_INPUT_CHARS: int = 80_000


# ---------------------------------------------------------------------------
# Token estimation
# Reference: s06_context_compact.py  estimate_tokens()
# ---------------------------------------------------------------------------

def estimate_tokens(messages: list[dict]) -> int:
    """
    Rough token estimate: total character count / 4.

    Reference: s06_context_compact.py — same formula.
    Claude Code uses actual API usage.input_tokens from the last response;
    we use the char-based approximation for simplicity.
    """
    return len(json.dumps(messages, default=str)) // 4


def should_auto_compact(messages: list[dict]) -> bool:
    """
    Return True when the estimated token count exceeds AUTO_COMPACT_THRESHOLD_CHARS/4.

    Reference: src/services/compact/autoCompact.ts  shouldAutoCompact()
    Claude Code checks actual input_tokens; we check char count.
    """
    return len(json.dumps(messages, default=str)) > AUTO_COMPACT_THRESHOLD_CHARS


# ---------------------------------------------------------------------------
# Layer 1 — micro_compact
# Reference: src/services/compact/apiMicrocompact.ts  (logic only; we do it
#            client-side rather than via the API context_management parameter)
#            s06_context_compact.py  micro_compact()
# ---------------------------------------------------------------------------

def micro_compact(messages: list[dict]) -> None:
    """
    In-place lightweight compaction.  Never raises.

    Pass 1 — Class B (Write / Edit):
      Clear large input fields (tool_use.input) for ALL occurrences because
      file content is already committed to disk and has zero residual value.

    Pass 2 — Class A (Bash / Agent):
      Collect all tool_result entries for these tools; replace the content of
      the oldest ones (beyond MICRO_COMPACT_KEEP_RECENT) with a placeholder.

    PRESERVE tools (Read, load_skill, TodoWrite) are never touched.

    Reference: Claude Code splits tools into TOOLS_CLEARABLE_RESULTS and
    TOOLS_CLEARABLE_USES.  We mirror that distinction without the API-side
    mechanics (no context_management field).
    """
    # ── Build tool_use_id → {name, block} map from assistant messages ────────
    tool_use_map: dict[str, dict[str, Any]] = {}
    for msg in messages:
        if msg.get("role") != "assistant":
            continue
        content = msg.get("content", [])
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                tool_use_map[block["id"]] = {
                    "name":  block.get("name", "unknown"),
                    "block": block,
                }

    # ── Pass 1: Class B — clear large tool_use.input fields ──────────────────
    for info in tool_use_map.values():
        if info["name"] not in CLEARABLE_INPUT_TOOLS:
            continue
        inp = info["block"].get("input")
        if not isinstance(inp, dict):
            continue
        fields_to_clear = _CLEARABLE_FIELDS.get(info["name"], [])
        for field in fields_to_clear:
            val = inp.get(field, "")
            if isinstance(val, str) and len(val) > _MIN_FIELD_LEN_TO_CLEAR:
                inp[field] = "[content cleared by micro_compact]"

    # ── Pass 2: Class A — replace old tool_result.content ────────────────────
    # Collect (result_block, tool_name) in message order.
    class_a_results: list[tuple[dict, str]] = []
    for msg in messages:
        if msg.get("role") != "user":
            continue
        content = msg.get("content", [])
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") != "tool_result":
                continue
            tool_id   = block.get("tool_use_id", "")
            tool_name = tool_use_map.get(tool_id, {}).get("name", "unknown")
            if tool_name in CLEARABLE_RESULT_TOOLS:
                class_a_results.append((block, tool_name))

    # Clear all but the most recent MICRO_COMPACT_KEEP_RECENT entries.
    if len(class_a_results) <= MICRO_COMPACT_KEEP_RECENT:
        return

    to_clear = class_a_results[:-MICRO_COMPACT_KEEP_RECENT]
    for block, tool_name in to_clear:
        current = block.get("content", "")
        if isinstance(current, str) and len(current) > 100:
            block["content"] = f"[Previous: {tool_name} output cleared by micro_compact]"


# ---------------------------------------------------------------------------
# Layer 2/3 — compact_conversation
# Reference: src/services/compact/compact.ts  compactConversation()
#            s06_context_compact.py            auto_compact()
# ---------------------------------------------------------------------------

def get_recently_read_files(
    messages: list[dict],
    max_files: int = POST_COMPACT_MAX_FILES,
) -> list[str]:
    """
    Scan messages in reverse and return the file paths of the most recently
    used Read tool calls (de-duplicated, preserving recency order).

    Reference: src/services/compact/compact.ts  createPostCompactFileAttachments()
    Claude Code uses a readFileState cache; we derive paths directly from the
    message history to avoid maintaining extra global state.
    """
    seen: set[str] = set()
    result: list[str] = []
    for msg in reversed(messages):
        if msg.get("role") != "assistant":
            continue
        content = msg.get("content", [])
        if not isinstance(content, list):
            continue
        for block in reversed(content):
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and block.get("name") == "Read":
                path = block.get("input", {}).get("file_path", "")
                if path and path not in seen:
                    seen.add(path)
                    result.append(path)
                    if len(result) >= max_files:
                        return result
    return result


def _build_file_restore_section(file_paths: list[str]) -> str:
    """
    Read each file from disk and return a formatted section to append to the
    compact summary so the model retains the most recently used file contents.

    Reference: src/services/compact/compact.ts  createPostCompactFileAttachments()
    Claude Code re-reads files via FileReadTool with a token budget;
    we read directly from disk and truncate by character count.
    """
    if not file_paths:
        return ""

    parts: list[str] = [
        "---\n[Post-compact file restore: contents of recently read files]"
    ]
    restored = 0
    for path in file_paths:
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue  # file missing or unreadable — skip silently
        if len(text) > POST_COMPACT_MAX_FILE_CHARS:
            text = (
                text[:POST_COMPACT_MAX_FILE_CHARS]
                + f"\n... (truncated at {POST_COMPACT_MAX_FILE_CHARS} chars)"
            )
        parts.append(f"\nFile: {path}\n{text}")
        restored += 1

    if restored == 0:
        return ""
    return "\n".join(parts)


def _call_llm_for_summary(prompt: str) -> str:
    """
    Non-streaming LLM call that returns the summary text.
    Supports both the Anthropic and OpenAI providers configured in tifa.config.

    Reference: s06_context_compact.py  auto_compact() — direct client.messages.create()
    Claude Code uses a forked agent with prompt-cache sharing; we use a plain
    synchronous API call for simplicity.
    """
    from tifa.config import LLM_PROVIDER  # avoid circular import at module level

    system = (
        "You are a helpful assistant tasked with summarizing coding sessions. "
        "Be concise but preserve all technical details, file paths, and code snippets."
    )

    if LLM_PROVIDER == "anthropic":
        import anthropic
        from tifa.config import ANTHROPIC_API_KEY, ANTHROPIC_MODEL

        client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
        response = client.messages.create(
            model=ANTHROPIC_MODEL,
            max_tokens=_SUMMARY_MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": prompt}],
        )
        return next(
            (b.text for b in response.content if hasattr(b, "text")), ""
        )
    else:
        from openai import OpenAI
        from tifa.config import OPENAI_API_KEY, OPENAI_BASE_URL, OPENAI_MODEL

        client_kwargs: dict[str, Any] = {"api_key": OPENAI_API_KEY}
        if OPENAI_BASE_URL and OPENAI_BASE_URL.lower() != "none":
            client_kwargs["base_url"] = OPENAI_BASE_URL
        client = OpenAI(**client_kwargs)
        response = client.chat.completions.create(
            model=OPENAI_MODEL,
            max_tokens=_SUMMARY_MAX_TOKENS,
            messages=[
                {"role": "system", "content": system},
                {"role": "user",   "content": prompt},
            ],
        )
        return response.choices[0].message.content or ""


def compact_conversation(
    messages: list[dict],
    custom_instructions: str | None = None,
) -> list[dict]:
    """
    Full compaction: save transcript → LLM summary → replace history → restore files.

    Returns a NEW messages list (two items: summary user message + assistant ack).
    Does NOT modify the input list.

    Reference: src/services/compact/compact.ts  compactConversation()
    Differences from the reference:
      - No forked agent (direct API call).
      - No messagesToKeep (full replacement).
      - No hooks (PreCompact / PostCompact / SessionStart).
      - Summary is 6 sections instead of 9.
      - File restore appended to the summary message, not as separate attachments.
    """
    if not messages:
        return messages

    # ── Step 1: Save full transcript to disk ─────────────────────────────────
    # Reference: s06_context_compact.py  TRANSCRIPT_DIR / transcript_{ts}.jsonl
    TRANSCRIPT_DIR.mkdir(parents=True, exist_ok=True)
    transcript_path = TRANSCRIPT_DIR / f"transcript_{int(time.time())}.jsonl"
    try:
        with open(transcript_path, "w", encoding="utf-8") as fh:
            for msg in messages:
                fh.write(json.dumps(msg, default=str) + "\n")
    except Exception:
        transcript_path = Path("(save failed)")

    # ── Step 2: Scan recently read files BEFORE replacing history ────────────
    recent_files = get_recently_read_files(messages)

    # ── Step 3: Build summary prompt ─────────────────────────────────────────
    # Take the tail of the serialised conversation so the prompt stays within
    # the model's context window even for very long sessions.
    conversation_text = json.dumps(messages, default=str)[-_SUMMARY_MAX_INPUT_CHARS:]

    focus_line = (
        f"\n\nSpecial focus: {custom_instructions}" if custom_instructions else ""
    )

    prompt = f"""Summarize the following coding-session conversation for continuity.
Produce exactly 6 sections (use these exact headings):

## 1. Primary Request and Intent
What the user explicitly asked for. Original wording preferred.

## 2. Work Completed
What was accomplished, what the results were, key findings.

## 3. Key Files and Code
File paths and important code snippets (quote verbatim where relevant).

## 4. Errors and Fixes
Problems encountered, debugging steps, solutions applied.

## 5. Pending Tasks
Anything not yet finished. Current todo list state if known.

## 6. Current Status and Next Step
What was happening at the end of the conversation.
Suggested next action (quote the conversation if helpful).{focus_line}

Conversation to summarize:
{conversation_text}"""

    print("\n[tifa] Generating summary…", flush=True)
    summary = _call_llm_for_summary(prompt)
    if not summary:
        summary = "(Summary generation failed — please review the transcript.)"

    # ── Step 4: Build file-restore section ───────────────────────────────────
    file_section = _build_file_restore_section(recent_files)

    # ── Step 5: Construct new messages ───────────────────────────────────────
    # Reference: src/services/compact/compact.ts  buildPostCompactMessages()
    # Claude Code: [boundaryMarker, summaryMessage, ...attachments, ...hookResults]
    # Tifa nano:   [user: summary+files, assistant: ack]
    #
    # The assistant acknowledgment is required so the NEXT user message does not
    # create two consecutive user messages (which the API rejects).
    summary_content = (
        f"[Conversation compacted. Full transcript: {transcript_path}]\n\n"
        f"{summary}"
    )
    if file_section:
        summary_content += f"\n\n{file_section}"

    new_messages: list[dict] = [
        {
            "role": "user",
            "content": summary_content,
        },
        {
            "role": "assistant",
            "content": [
                {
                    "type": "text",
                    "text": (
                        "Context compacted. I have reviewed the summary and restored "
                        "recently read files. Ready to continue."
                    ),
                }
            ],
        },
    ]

    return new_messages
