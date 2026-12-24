from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def read_memory(repo_dir: Path) -> str:
    p = repo_dir / ".smitharness" / "memory.md"
    if not p.exists():
        return ""
    return p.read_text(encoding="utf-8", errors="replace").strip()


def write_memory(repo_dir: Path, content: str, max_chars: int = 8000) -> str:
    """Persist curated project memory inside the game's Git repo (.smitharness/memory.md)."""
    cleaned = content.strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars] + "\n\n<!-- compacted by Smitharness -->"
    p = repo_dir / ".smitharness" / "memory.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(cleaned + "\n", encoding="utf-8")
    return cleaned


def append_lessons(repo_dir: Path, lessons: list[dict[str, Any]]) -> int:
    if not lessons:
        return 0
    p = repo_dir / ".smitharness" / "lessons.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with p.open("a", encoding="utf-8") as fh:
        for item in lessons:
            record = {
                "ts": datetime.now(timezone.utc).isoformat(),
                "discipline": item.get("discipline", "godot_dev"),
                "agent": item.get("agent", "codex"),
                "symptom": str(item.get("symptom") or "").strip(),
                "root_cause": str(item.get("root_cause") or "").strip(),
                "resolution": str(item.get("resolution") or "").strip(),
                "check_rule": str(item.get("check_rule") or "").strip(),
            }
            if record["symptom"] or record["resolution"]:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
                count += 1
    return count
