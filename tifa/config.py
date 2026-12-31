"""
config.py — Runtime configuration for tifa-code.

Loads .env at import time (same pattern as AI_agent/main.py which calls
load_dotenv(dotenv_path="keys.env")).  All other modules import from here
instead of reading os.environ directly, so there is one place to change
provider settings.

LLM_PROVIDER controls which backend the agentic loop uses:
  "openai"    — OpenAI-compatible API (default; supports custom endpoints)
  "anthropic" — Anthropic API (requires a valid ANTHROPIC_API_KEY)

Reference: AI_agent/main.py  build_llm() — provider selection pattern.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Load .env from the project root (parent of the tifa/ package directory).
# This mirrors AI_agent/main.py: load_dotenv(dotenv_path="keys.env")
# ---------------------------------------------------------------------------
_ENV_PATH = Path(__file__).parent.parent / ".env"
load_dotenv(dotenv_path=_ENV_PATH, override=False)

# ---------------------------------------------------------------------------
# Provider selection
# ---------------------------------------------------------------------------
LLM_PROVIDER: str = os.environ.get("LLM_PROVIDER", "openai").lower().strip()

# ---------------------------------------------------------------------------
# OpenAI / compatible-proxy settings
# Reference: AI_agent/main.py  build_llm() — reads OPENAI_BASE_URL, OPENAI_MODEL
# ---------------------------------------------------------------------------
OPENAI_API_KEY: str = os.environ.get("OPENAI_API_KEY", "")
OPENAI_BASE_URL: str = os.environ.get("OPENAI_BASE_URL", "").strip()
OPENAI_MODEL: str = os.environ.get("OPENAI_MODEL", "gpt-4.1")

# ---------------------------------------------------------------------------
# Anthropic settings
# Reference: src/utils/model/configs.ts  opus46 → 'claude-opus-4-6'
# ---------------------------------------------------------------------------
ANTHROPIC_API_KEY: str = os.environ.get("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL: str = os.environ.get("ANTHROPIC_MODEL", "claude-opus-4-6")

# ---------------------------------------------------------------------------
# Derived: the model name actually used in API calls (for display / logging)
# ---------------------------------------------------------------------------
ACTIVE_MODEL: str = OPENAI_MODEL if LLM_PROVIDER == "openai" else ANTHROPIC_MODEL
