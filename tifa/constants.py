"""
constants.py — Shared constants for tifa-code.

Reference: src/utils/model/model.ts   getDefaultMainLoopModel()
           src/utils/model/configs.ts  CLAUDE_OPUS_4_6_CONFIG

The reference resolves the main-loop model as:
  getDefaultMainLoopModel()
    → getModelStrings().opus46
    → ALL_MODEL_CONFIGS['opus46']['firstParty']
    → 'claude-opus-4-6'

We hardcode that resolved value here.  If you want to override it at
runtime, set the ANTHROPIC_MODEL environment variable (same as the reference).
"""

import os

# ---------------------------------------------------------------------------
# Main agentic-loop model
# Reference: src/utils/model/model.ts  getDefaultMainLoopModel() → 'claude-opus-4-6'
# ---------------------------------------------------------------------------
MAIN_LOOP_MODEL: str = os.environ.get("ANTHROPIC_MODEL", "claude-opus-4-6")

# ---------------------------------------------------------------------------
# Maximum number of agentic-loop iterations (API calls) per user prompt.
# Reference: src/query.ts  QueryParams.maxTurns  (default: unbounded in the
# reference, guarded by token budgets).  We use a hard cap for safety.
# ---------------------------------------------------------------------------
MAX_TURNS: int = 20

# ---------------------------------------------------------------------------
# Maximum output tokens per API call.
# Reference: src/utils/context.ts  DEFAULT_MAX_TOKENS / ESCALATED_MAX_TOKENS
# The reference escalates to 64k for extended thinking; we use 8k.
# ---------------------------------------------------------------------------
MAX_TOKENS: int = 8096

# ---------------------------------------------------------------------------
# Context compact constants
# Reference: src/services/compact/ (Claude Code)
# ---------------------------------------------------------------------------
from pathlib import Path

# micro_compact: keep the most recent N tool_result entries for Class A tools
# (Bash, Agent).  Older ones are replaced with a short placeholder.
# Reference: s06_context_compact.py  KEEP_RECENT = 3
MICRO_COMPACT_KEEP_RECENT: int = 3

# auto_compact trigger: estimated character count (~4 chars per token).
# 50_000 tokens × 4 = 200_000 chars — leaves ample headroom for a 200K model.
# Reference: Claude Code  getAutoCompactThreshold() ≈ 167_000 tokens for 200K window
AUTO_COMPACT_THRESHOLD_CHARS: int = 200_000

# compactConversation: restore at most this many recently-read files after compaction.
POST_COMPACT_MAX_FILES: int = 3

# compactConversation: truncate each restored file to this many characters.
POST_COMPACT_MAX_FILE_CHARS: int = 5_000

# Directory where full conversation transcripts are saved before compaction.
# Reference: s06_context_compact.py  TRANSCRIPT_DIR = WORKDIR / ".transcripts"
TRANSCRIPT_DIR: Path = Path.home() / ".tifa" / "transcripts"
