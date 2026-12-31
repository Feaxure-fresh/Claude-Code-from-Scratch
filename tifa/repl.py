"""
repl.py — Interactive REPL loop for tifa-code.

Reference: src/screens/REPL.tsx  (5005-line React/Ink component)
           src/replLauncher.tsx

The reference REPL is a full React application rendered by Ink that manages:
  - Rich multi-line text input with vim mode and history search
  - A virtual scrollable message list
  - Real-time tool progress indicators and spinners
  - Permission dialogs, cost display, and keybinding handlers
  - Paste reference tracking ([Pasted text #N])

Nano version: a prompt_toolkit REPL.  PromptSession provides up-arrow
history, bracketed-paste mode (so pasted newlines don't trigger premature
submission), and basic line editing.  The query() generator drives the same
agentic loop; we print events as they arrive.

The event-handling pattern mirrors the reference's onQueryEvent() callback
in REPL.tsx — one branch per yielded event type.
"""

from __future__ import annotations

import sys
from pathlib import Path

from prompt_toolkit import PromptSession
from prompt_toolkit.formatted_text import ANSI
from prompt_toolkit.history import FileHistory

from tifa.compact import compact_conversation, micro_compact, should_auto_compact
from tifa.config import ACTIVE_MODEL, LLM_PROVIDER
from tifa.query import query
from tifa.types import Message, QueryEvent, UserMessage

# ---------------------------------------------------------------------------
# ANSI helpers — minimal styling without a dependency.
# Reference: src/utils/theme.ts + Ink's <Text color="..."> props.
# ---------------------------------------------------------------------------
RESET = "\x1b[0m"
BOLD = "\x1b[1m"
DIM = "\x1b[2m"
CYAN = "\x1b[36m"
YELLOW = "\x1b[33m"


def start_repl() -> None:
    """
    Interactive entry point.

    Reference: src/replLauncher.tsx  launchRepl()
               REPL.tsx component mount
    """
    # Conversation history shared across all user prompts in this session.
    # Reference: REPL.tsx  const [messages, setMessages] = useState<Message[]>(...)
    conversation_history: list[Message] = []

    # Persistent prompt history stored at ~/.tifa/history.
    # Reference: Claude Code  ~/.claude/history.jsonl  (history.ts)
    # prompt_toolkit's FileHistory persists entries across sessions so
    # up-arrow works just like in the reference.
    _history_path = Path.home() / ".tifa" / "history"
    _history_path.parent.mkdir(parents=True, exist_ok=True)
    session: PromptSession = PromptSession(
        history=FileHistory(str(_history_path)),
    )

    from tifa.banner import print_banner
    print_banner(provider=LLM_PROVIDER, model=ACTIVE_MODEL)
    print(f"{DIM}Ctrl+C or Ctrl+D to exit{RESET}\n")

    while True:
        # -------------------------------------------------------------------------
        # Read user input.
        # Reference: REPL.tsx  PromptInput component → handlePromptSubmit()
        # -------------------------------------------------------------------------
        try:
            # ANSI() passes the escape-coded prompt string to prompt_toolkit
            # so the coloured "tifa>" prompt is rendered correctly.
            # prompt_toolkit automatically enables bracketed-paste mode, so
            # pasted text containing \n is buffered as a single unit and does
            # not trigger premature submission.
            # Reference: Claude Code  src/ink/termio/dec.ts  BRACKETED_PASTE
            raw_input = session.prompt(ANSI(f"{BOLD}{CYAN}tifa>{RESET} "))
        except (EOFError, KeyboardInterrupt):
            print("\nBye.")
            break

        user_input = raw_input.strip()
        if not user_input:
            continue

        # Built-in slash commands.
        # Reference: src/commands.ts  command registry + REPL.tsx dispatch
        if user_input == "/clear":
            conversation_history.clear()
            print(f"{DIM}Conversation cleared.{RESET}")
            continue
        if user_input in ("/exit", "/quit"):
            print("Bye.")
            break
        if user_input == "/help":
            print(
                f"{BOLD}Commands:{RESET}\n"
                "  /clear           — clear conversation history\n"
                "  /compact [focus] — compress conversation history (optional focus hint)\n"
                "  /exit            — quit\n"
                "  /help            — show this message\n"
            )
            continue

        # /compact [optional focus instructions]
        # Reference: src/commands/compact/compact.ts  call()
        # Manually trigger compactConversation regardless of token count.
        if user_input.startswith("/compact"):
            if not conversation_history:
                print(f"{DIM}Nothing to compact yet.{RESET}")
                continue
            custom = user_input[len("/compact"):].strip() or None
            print(f"\n{DIM}[tifa] Compacting conversation…{RESET}")
            try:
                new_msgs = compact_conversation(conversation_history, custom)
                conversation_history[:] = new_msgs
                print(f"{DIM}[tifa] Done. History replaced with summary + assistant ack.{RESET}\n")
            except Exception as exc:
                print(f"\n{YELLOW}[tifa] Compact failed: {exc}{RESET}")
            continue

        # Append the user message to history before querying.
        # Reference: REPL.tsx  setMessages(old => [...old, newUserMessage])
        user_message: UserMessage = {
            "role": "user",
            "content": [{"type": "text", "text": user_input}],
        }
        conversation_history.append(user_message)

        # ── Layer 1: micro_compact — silent, every turn ───────────────────────
        # Replace old Bash/Agent tool_result content with placeholders, and
        # clear large Write/Edit tool_use.input fields (already on disk).
        # Reference: s06_context_compact.py  micro_compact()
        micro_compact(conversation_history)

        # ── Layer 2: auto_compact — when char count exceeds threshold ─────────
        # Reference: src/services/compact/autoCompact.ts  autoCompactIfNeeded()
        if should_auto_compact(conversation_history):
            print(f"\n{DIM}[tifa] Context too long — auto-compacting…{RESET}")
            try:
                new_msgs = compact_conversation(conversation_history)
                conversation_history[:] = new_msgs
                print(f"{DIM}[tifa] Auto-compact done.{RESET}\n")
            except Exception as exc:
                print(f"\n{YELLOW}[tifa] Auto-compact failed: {exc}{RESET}")

        print()  # blank line before assistant output

        # -------------------------------------------------------------------------
        # Drive the query generator and handle each yielded event.
        # Reference: REPL.tsx
        #   for await (const event of query({ messages, systemPrompt, … })) {
        #     onQueryEvent(event)
        #   }
        # -------------------------------------------------------------------------
        try:
            for event in query(conversation_history):
                _on_query_event(event, conversation_history)
        except KeyboardInterrupt:
            print(f"\n{YELLOW}[interrupted]{RESET}")
        except Exception as e:
            print(f"\n{YELLOW}Error:{RESET} {e}", file=sys.stderr)
            # Remove the user message we added so the broken turn doesn't
            # corrupt the history.
            if conversation_history and conversation_history[-1]["role"] == "user":
                conversation_history.pop()

        print()  # blank line after assistant turn


def _on_query_event(event: QueryEvent, history: list[Message]) -> None:
    """
    Handle one event yielded by query().

    Reference: REPL.tsx  onQueryEvent(event) — routes to setMessages(),
    text streaming, tool result rendering, etc.

    We print incrementally instead of re-rendering a full React tree.
    """
    # ---- text delta: stream to terminal without a newline ----
    # Reference: onQueryEvent receives StreamEvent { type: 'text' } and
    # appends the chunk to the assistant message being built in state.
    if event.get("type") == "text":
        sys.stdout.write(event["text"])       # type: ignore[index]
        sys.stdout.flush()
        return

    # ---- request start: no visible output (spinner in reference) ----
    # Reference: REPL.tsx shows a <SpinnerWithVerb> component while waiting.
    if event.get("type") == "request_start":
        return

    role = event.get("role")

    # ---- complete assistant message: print tool-call headers, then done ----
    # Reference: REPL.tsx renders each tool_use block as a progress indicator
    # with a ⏺ spinner label (e.g. "⏺ Running bash…") while it executes.
    if role == "assistant":
        last = history[-1] if history else None
        if not last or last.get("role") != "assistant":
            history.append(event)       # type: ignore[arg-type]

        # Print a ⏺ header for each tool_use block in this assistant turn.
        # Reference: REPL.tsx <ToolUseBlock> renders the tool name + verb.
        _TOOL_VERB = {
            "Bash":      "Running bash",
            "Read":      "Reading file",
            "Write":     "Writing file",
            "Edit":      "Editing file",
            "TodoWrite": "Updating todo list",
            "Agent":     "Launching sub-agent",
        }
        agent_calls = [
            b for b in event.get("content", [])   # type: ignore[union-attr]
            if b.get("type") == "tool_use" and b.get("name") == "Agent"
        ]
        if len(agent_calls) > 1:
            print(f"\n{CYAN}⏺{RESET} Launching {len(agent_calls)} sub-agents in parallel")

        for block in event.get("content", []):          # type: ignore[union-attr]
            if block.get("type") == "tool_use":
                name = block.get("name", "")
                verb = _TOOL_VERB.get(name, f"Calling {name}")
                inp  = block.get("input", {})
                # Show the most useful identifier for each tool.
                if name == "Bash":
                    detail = inp.get("command", "")[:60]
                elif name in ("Read", "Write", "Edit"):
                    detail = inp.get("file_path", "")
                elif name == "TodoWrite":
                    n = len(inp.get("todos", []))
                    detail = f"{n} item{'s' if n != 1 else ''}"
                elif name == "Agent":
                    prompt = inp.get("prompt", "")
                    detail = prompt[:60].replace("\n", " ")
                    if len(prompt) > 60:
                        detail += "…"
                else:
                    detail = ""
                suffix = f" {DIM}{detail}{RESET}" if detail else ""
                print(f"\n{CYAN}⏺{RESET} {verb}{suffix}")
        return

    # ---- user message (tool results): display a compact summary ----
    # Reference: REPL.tsx renders tool result messages via
    #   tool.renderToolResultMessage(content, progressMessages, options)
    if role == "user":
        last = history[-1] if history else None
        if not last or last.get("role") != "user":
            history.append(event)       # type: ignore[arg-type]

        for block in event.get("content", []):          # type: ignore[union-attr]
            if block.get("type") == "tool_result":
                result_text = block.get("content", "")
                if not isinstance(result_text, str):
                    import json
                    result_text = json.dumps(result_text)

                # TodoWrite results are already rendered by _render_todos()
                # (printed to stderr inside the tool).  Skip the noisy echo.
                if result_text.startswith("Todos updated"):
                    continue

                # Truncate long outputs for display; full text stays in history.
                preview = (
                    result_text[:500] + f"\n{DIM}… (truncated){RESET}"
                    if len(result_text) > 500
                    else result_text
                )
                print(f"\n{DIM}[tool_result]{RESET}\n{preview}")
        return
