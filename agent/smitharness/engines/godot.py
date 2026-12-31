from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from smitharness.engines.base import EngineCapability, EngineExportResult, EngineVerifyResult, WorkspaceMode
from smitharness.harness.godot_3d import export_godot_web, verify_godot_project
from smitharness.harness.web_qa import WebQAResult, verify_web_build

if TYPE_CHECKING:
    from smitharness.config import AgentConfig


class GodotEngineAdapter:
    engine_id: str = "godot"
    display_name: str = "Godot 4"
    workspace_mode: WorkspaceMode = "worktree"
    template_name: str = "godot-3d-starter"
    project_marker: str = "game/project.godot"
    asset_models_rel: str = "game/assets/models"
    asset_audio_rel: str = "game/assets/audio"
    bootstrap_placeholders: tuple[str, ...] = (
        "README.md",
        "AGENTS.md",
        "docs/product/gdd.md",
        "docs/product/art-bible.md",
        "docs/product/audio-bible.md",
        "game/project.godot",
    )

    def probe(self, cfg: "AgentConfig") -> EngineCapability:
        raw = os.path.expanduser(cfg.tools.godot or "")
        exe = raw if (raw and Path(raw).exists()) else (shutil.which(raw) if raw else None)
        if not exe:
            return EngineCapability(available=False)
        ver = ""
        try:
            res = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=10)
            lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
            ver = lines[0] if lines else ""
        except Exception:
            ver = ""
        return EngineCapability(available=bool(ver), version=ver, platforms=["web"])

    def skills_for_discipline(self, discipline: str) -> list[str]:
        mapping = {
            "product": ["godot-3d-architecture"],
            "tech": ["godot-3d-architecture"],
            "blender_3d": ["blender-pbr-asset"],
            "audio": ["procedural-audio"],
            "ui": ["godot-ui-hud"],
            "godot_dev": ["godot-3d-architecture", "godot-ui-hud"],
            "engine_dev": ["godot-3d-architecture", "godot-ui-hud"],
            "qa": ["godot-3d-qa"],
        }
        return mapping.get(discipline, ["godot-3d-architecture"])

    def reflect_skill_names(self) -> list[str]:
        return ["godot-3d-architecture", "blender-pbr-asset", "procedural-audio", "godot-ui-hud", "godot-3d-qa"]

    def planner_rules(self) -> str:
        return (
            "Target Engine: Godot 4 (Compatibility 3D / Single-threaded WebGL 2.0).\n"
            "- Always keep Godot 3D assets compatible with WebGL 2.0 (gl_compatibility, low-to-mid poly PBR .glb, local AI .ogg looping BGM & .wav Foley SFX via smitharness-media when available).\n"
            "- Avoid parallel-migration test deadlocks: whenever two or more asset tasks break existing file contracts, chain downstream engine_dev/godot_dev integration tasks linearly.\n"
            "- Prefer discipline='engine_dev' (or 'godot_dev') for Godot gameplay/scene work."
        )

    def prompt_rules(self, cfg: "AgentConfig", repo_dir: Path) -> str:
        return (
            f"- Game Engine: Godot 4 (`{cfg.tools.godot}`)\n"
            f"- Mirror 3D GLB assets to `{self.asset_models_rel}/` and audio clips to `{self.asset_audio_rel}/` (byte-identical SHA-256).\n"
            f"- Keep Godot 3D rendering strictly compatible with `gl_compatibility` (WebGL 2.0) and single-threaded Web audio (`Sample`).\n"
            f"- Validate Godot project & tests locally before finishing: `smitharness-tool godot-verify --repo .` (or `smitharness-tool engine-verify --repo .`)."
        )

    def validate_audio_meta(self, mirrored_audio: Path) -> list[str]:
        issues: list[str] = []
        imp_file = Path(str(mirrored_audio) + ".import")
        if not imp_file.exists():
            return issues
        imp_text = imp_file.read_text(encoding="utf-8", errors="ignore")
        low_name = mirrored_audio.name.lower()
        if low_name.startswith("sfx_") and mirrored_audio.suffix.lower() == ".wav":
            for ln in imp_text.splitlines():
                s = ln.strip()
                if s.startswith("edit/loop_mode="):
                    mode = s.split("=", 1)[1].strip()
                    if mode in ("2", "3", "4"):
                        issues.append(
                            f"One-shot SFX {mirrored_audio.name}.import has looping enabled (edit/loop_mode={mode}; must be 1/Disabled)"
                        )
        elif low_name.startswith("bgm_") and mirrored_audio.suffix.lower() == ".ogg":
            for ln in imp_text.splitlines():
                if ln.strip() == "loop=false":
                    issues.append(f"Looping BGM {mirrored_audio.name}.import has loop=false (must be loop=true)")
        return issues

    def verify_project(self, cfg: "AgentConfig", repo_dir: Path, timeout_sec: int = 180) -> EngineVerifyResult:
        res = verify_godot_project(cfg.tools.godot, repo_dir, timeout_sec=timeout_sec)
        return EngineVerifyResult(
            passed=res.passed,
            import_ok=res.import_ok,
            tests_ok=res.tests_ok,
            engine=self.engine_id,
            test_details=res.test_details,
            errors=res.errors,
        )

    def export_build(
        self,
        cfg: "AgentConfig",
        repo_dir: Path,
        out_dir: Path,
        timeout_sec: int = 300,
        target_platform: str = "",
    ) -> EngineExportResult:
        res = export_godot_web(cfg.tools.godot, repo_dir, out_dir, timeout_sec=timeout_sec)
        return EngineExportResult(
            passed=res.passed,
            engine=self.engine_id,
            zip_path=res.zip_path,
            web_dir=res.web_dir,
            bundle_mb=res.bundle_mb,
            file_count=res.file_count,
            errors=res.errors,
        )

    def run_runtime_qa(
        self,
        cfg: "AgentConfig",
        export_res: EngineExportResult,
        repo_dir: Path,
        out_dir: Path,
    ) -> WebQAResult | None:
        if not export_res.passed or not export_res.web_dir:
            return None
        qa_script = repo_dir / ".smitharness" / "qa_script.json"
        return verify_web_build(
            Path(export_res.web_dir),
            out_dir / "screenshots",
            chrome_bin=cfg.tools.chrome,
            qa_script_path=qa_script if qa_script.exists() else None,
        )
