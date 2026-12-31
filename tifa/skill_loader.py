"""
skill_loader.py — Two-layer skill loading for tifa-code.

Layer 1: Lightweight metadata (name + description) injected into the system
         prompt so the model knows skills exist without paying the full token
         cost of every skill body.

Layer 2: Full SKILL.md body returned via tool_result only when the model
         explicitly calls load_skill(name).

Reference: src/skills/loadSkillsDir.ts  loadSkillsFromSkillsDir()
           src/tools/SkillTool/prompt.ts  getPrompt() / formatCommandsWithinBudget()

Skill directory priority (lower index = lower priority, higher index wins on
name collision — same pattern as Claude Code's project > user > builtin):

  1. builtin : tifa/skills/           (shipped with tifa-code)
  2. user    : ~/.tifa/skills/        (user's personal skills)
  3. project : <cwd>/.tifa/skills/    (project-specific skills)

Users add custom skills by creating SKILL.md files in ~/.tifa/skills/<name>/
or .tifa/skills/<name>/ — no source code edits required.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Directory resolution
# Reference: src/skills/loadSkillsDir.ts  discoverSkillDirsForPaths()
# ---------------------------------------------------------------------------

def _get_skill_dirs() -> list[tuple[str, Path]]:
    """
    Return skill directories in ascending priority order.
    Higher-priority directories override lower-priority ones on name collision.
    """
    dirs: list[tuple[str, Path]] = []

    builtin_dir = Path(__file__).parent / "skills"
    dirs.append(("builtin", builtin_dir))

    user_dir = Path.home() / ".tifa" / "skills"
    dirs.append(("user", user_dir))

    project_dir = Path.cwd() / ".tifa" / "skills"
    dirs.append(("project", project_dir))

    return dirs


# ---------------------------------------------------------------------------
# SkillLoader
# Reference: src/skills/loadSkillsDir.ts  loadSkillsFromSkillsDir()
#            src/tools/SkillTool/prompt.ts  getPrompt()
# ---------------------------------------------------------------------------

class SkillLoader:
    """
    Scans skill directories, parses SKILL.md frontmatter, and exposes two
    public methods consumed by query.py and skill_tool.py.

    get_system_prompt_section() → Layer 1 (thin listing for system prompt)
    get_skill_body(name)        → Layer 2 (full body for tool_result)
    """

    def __init__(self) -> None:
        # name → {meta, body, source, path}
        self.skills: dict[str, dict[str, Any]] = {}
        self._load_all()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _parse_frontmatter(self, text: str) -> tuple[dict[str, str], str]:
        """
        Split YAML frontmatter (between --- delimiters) from body.

        Reference: src/skills/loadSkillsDir.ts  parseFrontmatter()
        """
        pattern = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)
        match = pattern.match(text)
        if not match:
            return {}, text

        meta: dict[str, str] = {}
        for line in match.group(1).splitlines():
            if ":" in line:
                key, _, value = line.partition(":")
                meta[key.strip()] = value.strip()

        body = text[match.end():]
        return meta, body

    def _load_all(self) -> None:
        """
        Walk all skill directories in priority order.
        Later directories override earlier ones for the same skill name.

        Reference: src/skills/loadSkillsDir.ts  loadSkillsFromSkillsDir() —
          scans each dir for SKILL.md files; last write wins on name collision.
        """
        for source_label, skill_dir in _get_skill_dirs():
            if not skill_dir.exists():
                continue
            for skill_file in sorted(skill_dir.rglob("SKILL.md")):
                try:
                    text = skill_file.read_text(encoding="utf-8")
                except OSError:
                    continue
                meta, body = self._parse_frontmatter(text)
                name = meta.get("name", skill_file.parent.name)
                self.skills[name] = {
                    "meta": meta,
                    "body": body,
                    "source": source_label,
                    "path": str(skill_file),
                }

    # ------------------------------------------------------------------
    # Layer 1 — thin listing injected into system prompt
    # Reference: src/tools/SkillTool/prompt.ts  formatCommandsWithinBudget()
    #   SKILL_BUDGET_CONTEXT_PERCENT = 0.01 — only name + short description
    # ------------------------------------------------------------------

    def get_system_prompt_section(self) -> str:
        """
        Return a compact multi-line string listing available skills.

        Included in the system prompt for non-subagent sessions so the model
        knows skills exist.  Each entry is one line: name + description only.
        Full body is NOT included here — that's Layer 2.
        """
        if not self.skills:
            return ""

        lines = [
            "# Available Skills",
            "Use the load_skill tool to get full instructions before starting a skill task.",
            "To add personal skills: create ~/.tifa/skills/<name>/SKILL.md",
            "To add project skills: create .tifa/skills/<name>/SKILL.md",
        ]
        for name, skill in self.skills.items():
            meta = skill["meta"]
            desc = meta.get("description", "")[:200]
            source = skill["source"]
            tag = f" [{source}]" if source != "builtin" else ""
            lines.append(f"  - {name}{tag}: {desc}")
            when = meta.get("when_to_use", "")
            if when:
                lines.append(f"    When: {when[:150]}")
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Layer 2 — full body returned as tool_result
    # Reference: src/tools/SkillTool/SkillTool.ts  call() →
    #   reads SKILL.md body, injects as user message (inline mode)
    # ------------------------------------------------------------------

    def get_skill_body(self, name: str) -> str:
        """
        Return the full SKILL.md body for the named skill, wrapped in a
        <skill> tag so the model knows where the injected content came from.

        Returns an error string if the skill is not found — the query loop
        passes this back to the model as a tool_result so it can self-correct.
        """
        skill = self.skills.get(name)
        if not skill:
            available = ", ".join(self.skills.keys()) or "none"
            return f"Error: Unknown skill '{name}'. Available skills: {available}"
        source = skill["source"]
        body = skill["body"].strip()
        return f'<skill name="{name}" source="{source}">\n{body}\n</skill>'

    # ------------------------------------------------------------------
    # Utility: list all skills for --skills CLI flag
    # ------------------------------------------------------------------

    def list_skills(self) -> None:
        """Print a human-readable skill listing to stdout."""
        if not self.skills:
            print("No skills found.")
            return
        for name, skill in self.skills.items():
            meta = skill["meta"]
            source = skill["source"]
            path = skill["path"]
            desc = meta.get("description", "(no description)")
            print(f"  {name}  [{source}]")
            print(f"    {desc}")
            print(f"    path: {path}")
            print()


# ---------------------------------------------------------------------------
# Module-level singleton — imported by skill_tool.py and query.py
# ---------------------------------------------------------------------------

SKILL_LOADER = SkillLoader()
