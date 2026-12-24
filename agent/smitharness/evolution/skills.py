from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass
class SkillVersion:
    name: str
    version: int
    path: Path


class SkillManager:
    """Manages versioned SKILL.md files with safe promotion and 1-click rollback."""

    def __init__(self, builtin_skills_dir: Path, knowledge_dir: Path) -> None:
        self.builtin_skills_dir = builtin_skills_dir
        self.knowledge_dir = knowledge_dir
        self.versions_dir = knowledge_dir / "skill_versions"
        self.versions_dir.mkdir(parents=True, exist_ok=True)

    def current_text(self, skill_name: str, repo_dir: Path | None = None) -> tuple[int, str]:
        if repo_dir is not None:
            override = repo_dir / ".smitharness" / "skills" / skill_name / "SKILL.md"
            meta = repo_dir / ".smitharness" / "skills" / skill_name / "meta.json"
            if override.exists():
                ver = 1
                if meta.exists():
                    try:
                        ver = int(json.loads(meta.read_text(encoding="utf-8")).get("version", 1))
                    except Exception:
                        ver = 1
                return ver, override.read_text(encoding="utf-8", errors="replace")
        builtin = self.builtin_skills_dir / skill_name / "SKILL.md"
        if builtin.exists():
            return 1, builtin.read_text(encoding="utf-8", errors="replace")
        return 0, ""

    def apply_project_skill_update(
        self,
        repo_dir: Path,
        skill_name: str,
        new_version: int,
        appended_guidance: str,
        proposal_id: str,
    ) -> Path:
        """Apply an approved skill optimization to .smitharness/skills/<skill>/SKILL.md with history backup."""
        cur_ver, cur_text = self.current_text(skill_name, repo_dir)
        skill_dir = repo_dir / ".smitharness" / "skills" / skill_name
        history_dir = skill_dir / "history"
        history_dir.mkdir(parents=True, exist_ok=True)
        if cur_text:
            (history_dir / f"v{cur_ver}.md").write_text(cur_text, encoding="utf-8")

        updated = cur_text.rstrip() + f"\n\n## Evolved Guidance (v{new_version} · {proposal_id})\n{appended_guidance.strip()}\n"
        target = skill_dir / "SKILL.md"
        target.write_text(updated, encoding="utf-8")
        (skill_dir / "meta.json").write_text(
            json.dumps(
                {
                    "skill_name": skill_name,
                    "version": new_version,
                    "previous_version": cur_ver,
                    "proposal_id": proposal_id,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return target

    def rollback_project_skill(self, repo_dir: Path, skill_name: str, target_version: int) -> bool:
        skill_dir = repo_dir / ".smitharness" / "skills" / skill_name
        backup = skill_dir / "history" / f"v{target_version}.md"
        if backup.exists():
            shutil.copy2(backup, skill_dir / "SKILL.md")
            (skill_dir / "meta.json").write_text(
                json.dumps(
                    {
                        "skill_name": skill_name,
                        "version": target_version,
                        "rolled_back_at": datetime.now(timezone.utc).isoformat(),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            return True
        if target_version <= 1:
            builtin = self.builtin_skills_dir / skill_name / "SKILL.md"
            if builtin.exists() and (skill_dir / "SKILL.md").exists():
                shutil.copy2(builtin, skill_dir / "SKILL.md")
                return True
        return False

    def evaluate_proposal_smoke(self, skill_name: str, diff_patch: str) -> dict[str, Any]:
        """Run deterministic structural checks on a proposed skill patch before presenting to Producer."""
        lines = [ln for ln in diff_patch.splitlines() if ln.strip()]
        has_actionable = any(word in diff_patch.lower() for word in ("must", "verify", "check", "avoid", "budget", "校验", "必须", "避免", "检查"))
        bounded_size = 20 <= len(diff_patch) <= 4000
        return {
            "skill_name": skill_name,
            "patch_lines": len(lines),
            "bounded_size": bounded_size,
            "actionable_rules": has_actionable,
            "smoke_passed": bounded_size and has_actionable,
        }
