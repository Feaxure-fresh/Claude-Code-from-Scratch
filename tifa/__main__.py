"""
tifa/__main__.py — Package entry point for tifa-code.

Reference: src/entrypoints/cli.tsx  (302-line dispatcher)
           src/main.tsx             (4683-line bootstrapper)

Two invocation styles:
  python -m tifa              # development, no install needed
  tifa                        # after  pip install -e .

Two runtime modes:
  tifa                        # interactive REPL
  tifa "do something"         # one-shot prompt, prints and exits

Configuration is loaded from .env in the project root (handled by
tifa/config.py via python-dotenv).  Switch providers by editing
LLM_PROVIDER in .env:
  LLM_PROVIDER=openai       # default — uses OPENAI_* settings
  LLM_PROVIDER=anthropic    # uses ANTHROPIC_API_KEY + ANTHROPIC_MODEL
"""

from __future__ import annotations

import sys


def main() -> None:
    # tifa.config loads .env and resolves all provider settings.
    # Import it first so every subsequent module sees the final config.
    from tifa.config import ACTIVE_MODEL, ANTHROPIC_API_KEY, LLM_PROVIDER, OPENAI_API_KEY

    # -------------------------------------------------------------------------
    # Guard: require the active provider's API key.
    # Reference: src/utils/auth.ts  getAnthropicApiKey() raises if missing.
    # -------------------------------------------------------------------------
    if LLM_PROVIDER == "anthropic" and not ANTHROPIC_API_KEY:
        print(
            "Error: LLM_PROVIDER is 'anthropic' but ANTHROPIC_API_KEY is not set.\n"
            "Set it in .env or the environment:\n"
            "  ANTHROPIC_API_KEY=sk-ant-...",
            file=sys.stderr,
        )
        sys.exit(1)

    if LLM_PROVIDER == "openai" and not OPENAI_API_KEY:
        print(
            "Error: LLM_PROVIDER is 'openai' but OPENAI_API_KEY is not set.\n"
            "Set it in .env or the environment:\n"
            "  OPENAI_API_KEY=...",
            file=sys.stderr,
        )
        sys.exit(1)

    # -------------------------------------------------------------------------
    # Mode detection
    # Reference: src/entrypoints/cli.tsx — argv dispatch
    # -------------------------------------------------------------------------
    args = sys.argv[1:]

    if args:
        # ---------------------------------------------------------------------
        # One-shot mode: tifa "<prompt>"
        # Reference: src/cli/print.ts — non-interactive output path.
        # ---------------------------------------------------------------------
        from tifa.query import query
        from tifa.types import UserMessage

        prompt = " ".join(args)
        user_message: UserMessage = {
            "role": "user",
            "content": [{"type": "text", "text": prompt}],
        }

        try:
            for event in query([user_message]):
                if event.get("type") == "text":
                    sys.stdout.write(event["text"])      # type: ignore[index]
                    sys.stdout.flush()
                if event.get("role") == "user":
                    for block in event.get("content", []):   # type: ignore[union-attr]
                        if block.get("type") == "tool_result":
                            print(
                                f"\n[tool_result]\n{block.get('content', '')}",
                                file=sys.stderr,
                            )
            print()
        except KeyboardInterrupt:
            print("\n[interrupted]", file=sys.stderr)
            sys.exit(1)
        except Exception as e:
            print(f"Error: {e}", file=sys.stderr)
            sys.exit(1)

    else:
        # ---------------------------------------------------------------------
        # Interactive REPL mode: tifa
        # Reference: src/replLauncher.tsx  launchRepl()
        # ---------------------------------------------------------------------
        from tifa.repl import start_repl

        start_repl()


if __name__ == "__main__":
    main()
