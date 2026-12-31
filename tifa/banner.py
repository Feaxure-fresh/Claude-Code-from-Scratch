"""
banner.py — Startup welcome banner for tifa-code.

Reference: Claude Code opening box (rendered by Ink Box component).
Nano version: pure ANSI + Unicode box-drawing characters, zero extra deps.

Call print_banner(provider, model) once at the top of start_repl().
"""

from __future__ import annotations

import os
import shutil

# ANSI codes — same constants as repl.py so they stay consistent.
RESET  = "\x1b[0m"
BOLD   = "\x1b[1m"
DIM    = "\x1b[2m"
CYAN   = "\x1b[36m"

# ── Hardcoded Unicode block art ───────────────────────────────────────────────
# Each string is the *visible* content (no ANSI codes), so len() gives the
# correct display width for padding calculations.

_TIFA: list[str] = [
    " ████████╗██╗███████╗ █████╗  ",
    "    ██╔══╝██║██╔════╝██╔══██╗ ",
    "    ██║   ██║█████╗  ███████║ ",
    "    ██║   ██║██╔══╝  ██╔══██║ ",
    "    ██║   ██║██║     ██║  ██║ ",
    "    ╚═╝   ╚═╝╚═╝     ╚═╝  ╚═╝ ",
]

_CODE: list[str] = [
    " ██████╗ ██████╗ ██████╗ ███████╗",
    "██╔════╝██╔═══██╗██╔══██╗██╔════╝",
    "██║     ██║   ██║██║  ██║█████╗  ",
    "██║     ██║   ██║██║  ██║██╔══╝  ",
    "╚██████╗╚██████╔╝██████╔╝███████╗",
    " ╚═════╝ ╚═════╝ ╚═════╝ ╚══════╝",
]


def print_banner(provider: str, model: str) -> None:
    """
    Print the welcome banner once at REPL startup.

    Args:
        provider — LLM_PROVIDER from tifa.config ("openai" or "anthropic")
        model    — ACTIVE_MODEL from tifa.config (e.g. "gpt-4.1")
    """
    # Use actual terminal width, but never go below 72 columns.
    term_width  = max(shutil.get_terminal_size((80, 24)).columns, 72)
    inner_width = term_width - 2   # subtract the two border characters

    # Box-drawing frame lines
    top    = "╭" + "─" * inner_width + "╮"
    bottom = "╰" + "─" * inner_width + "╯"
    empty  = "│" + " " * inner_width + "│"

    def row(text: str, color: str = "") -> str:
        """Left-pad text with 3 spaces inside the box; right-pad to fill width."""
        # 3 leading spaces + text + padding + 3 trailing spaces = inner_width
        padding = max(inner_width - 6 - len(text), 0)
        return f"│   {color}{text}{RESET}{' ' * padding}   │"

    # Replace $HOME with ~ for a shorter cwd display (same as Claude Code).
    cwd  = os.getcwd()
    home = os.path.expanduser("~")
    if cwd.startswith(home):
        cwd = "~" + cwd[len(home):]

    lines: list[str] = [
        top,
        empty,
        *[row(line, CYAN) for line in _TIFA],
        *[row(line, BOLD) for line in _CODE],
        empty,
        row(f"provider : {provider}  │  model : {model}", DIM),
        row(f"cwd      : {cwd}", DIM),
        empty,
        bottom,
    ]

    print("\n".join(lines))
    print()
