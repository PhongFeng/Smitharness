from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class SkillManager:
    """Manages versioned SKILL.md files with idempotent promotion and 1-click rollback."""

    def __init__(self, builtin_skills_dir: Path, knowledge_dir: Path) -> None:
        self.builtin_skills_dir = builtin_skills_dir
        self.knowledge_dir = knowledge_dir

    @staticmethod
    def _read_meta(skill_dir: Path) -> dict[str, Any]:
        meta_file = skill_dir / "meta.json"
        if not meta_file.exists():
            return {}
        try:
            parsed = json.loads(meta_file.read_text(encoding="utf-8"))
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}

    def current_text(self, skill_name: str, repo_dir: Path | None = None) -> tuple[int, str]:
        if repo_dir is not None:
            skill_dir = repo_dir / ".smitharness" / "skills" / skill_name
            override = skill_dir / "SKILL.md"
            if override.exists():
                meta = self._read_meta(skill_dir)
                try:
                    ver = int(meta.get("version", 1))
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
        """Idempotently apply an approved skill optimization to .smitharness/skills/<skill>/SKILL.md with history backup."""
        skill_dir = repo_dir / ".smitharness" / "skills" / skill_name
        target = skill_dir / "SKILL.md"
        meta = self._read_meta(skill_dir)
        applied_ids = [str(x) for x in (meta.get("applied_proposal_ids") or [])]
        rolled_back_ids = [str(x) for x in (meta.get("rolled_back_proposal_ids") or [])]
        if proposal_id and proposal_id in applied_ids and target.exists():
            return target

        cur_ver, cur_text = self.current_text(skill_name, repo_dir)
        history_dir = skill_dir / "history"
        history_dir.mkdir(parents=True, exist_ok=True)
        backup = history_dir / f"v{cur_ver}.md"
        if cur_text and not backup.exists():
            backup.write_text(cur_text, encoding="utf-8")

        updated = cur_text.rstrip() + f"\n\n## Evolved Guidance (v{new_version} · {proposal_id})\n{appended_guidance.strip()}\n"
        target.write_text(updated, encoding="utf-8")
        if proposal_id and proposal_id not in applied_ids:
            applied_ids.append(proposal_id)
        (skill_dir / "meta.json").write_text(
            json.dumps(
                {
                    "skill_name": skill_name,
                    "version": new_version,
                    "previous_version": cur_ver,
                    "proposal_id": proposal_id,
                    "applied_proposal_ids": applied_ids,
                    "rolled_back_proposal_ids": rolled_back_ids,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return target

    def rollback_project_skill(
        self,
        repo_dir: Path,
        skill_name: str,
        target_version: int,
        proposal_id: str = "",
    ) -> bool:
        skill_dir = repo_dir / ".smitharness" / "skills" / skill_name
        meta = self._read_meta(skill_dir)
        applied_ids = [str(x) for x in (meta.get("applied_proposal_ids") or [])]
        rolled_back_ids = [str(x) for x in (meta.get("rolled_back_proposal_ids") or [])]
        if proposal_id and proposal_id in rolled_back_ids:
            return False

        def _save_meta() -> None:
            if proposal_id and proposal_id not in rolled_back_ids:
                rolled_back_ids.append(proposal_id)
            (skill_dir / "meta.json").write_text(
                json.dumps(
                    {
                        "skill_name": skill_name,
                        "version": target_version,
                        "applied_proposal_ids": applied_ids,
                        "rolled_back_proposal_ids": rolled_back_ids,
                        "rolled_back_at": datetime.now(timezone.utc).isoformat(),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )

        backup = skill_dir / "history" / f"v{target_version}.md"
        if backup.exists():
            shutil.copy2(backup, skill_dir / "SKILL.md")
            _save_meta()
            return True
        if target_version <= 1:
            builtin = self.builtin_skills_dir / skill_name / "SKILL.md"
            if builtin.exists() and (skill_dir / "SKILL.md").exists():
                shutil.copy2(builtin, skill_dir / "SKILL.md")
                _save_meta()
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
