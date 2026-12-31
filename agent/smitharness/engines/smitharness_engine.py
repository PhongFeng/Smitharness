from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any

from smitharness.engines.base import EngineCapability, EngineExportResult, EngineVerifyResult, WorkspaceMode
from smitharness.harness.web_qa import WebQAResult, verify_web_build
from smitharness.subagents.base import sanitized_env

if TYPE_CHECKING:
    from smitharness.config import AgentConfig


class SmitharnessEngineAdapter:
    engine_id: str = "smitharness"
    display_name: str = "Smitharness Engine"
    workspace_mode: WorkspaceMode = "worktree"
    template_name: str = "smitharness-engine-starter"
    project_marker: str = "game/engine.config.json"
    asset_models_rel: str = "game/assets/models"
    asset_audio_rel: str = "game/assets/audio"
    bootstrap_placeholders: tuple[str, ...] = (
        "README.md",
        "AGENTS.md",
        "docs/product/gdd.md",
        ".smitharness/memory.md",
        "game/package.json",
        "game/engine.config.json",
        "game/index.html",
        "game/ui/hud.ui.json",
    )

    @staticmethod
    def _resolve_node(cfg: "AgentConfig") -> str:
        if cfg.tools.node:
            expanded = os.path.expanduser(cfg.tools.node)
            if Path(expanded).exists():
                return expanded
            found = shutil.which(expanded)
            if found:
                return found
        return shutil.which("node") or ""

    @staticmethod
    def _ensure_game_node_modules(cfg: "AgentConfig", repo_dir: Path) -> None:
        """Link @smitharness/engine and core toolchain deps into isolated game worktrees when node_modules is absent."""
        game_dir = repo_dir / "game"
        engine_dir = cfg.engine_dir
        if not game_dir.exists() or not engine_dir.exists():
            return
        nm = game_dir / "node_modules"
        nm.mkdir(parents=True, exist_ok=True)
        scoped = nm / "@smitharness"
        scoped.mkdir(parents=True, exist_ok=True)
        pkg_link = scoped / "engine"
        if not pkg_link.exists() and not pkg_link.is_symlink():
            try:
                pkg_link.symlink_to(engine_dir.resolve(), target_is_directory=True)
            except OSError:
                pass
        engine_nm = engine_dir / "node_modules"
        if engine_nm.exists():
            for name in ("typescript", "vite", "vitest", ".bin"):
                src = engine_nm / name
                dst = nm / name
                if src.exists() and not dst.exists() and not dst.is_symlink():
                    try:
                        dst.symlink_to(src.resolve(), target_is_directory=src.is_dir())
                    except OSError:
                        pass

    @staticmethod
    def _resolve_cli(cfg: "AgentConfig") -> tuple[list[str], str]:
        # Prefer explicit config, then Smitharness repo engine/dist/cli/index.js, then PATH smitharness-engine
        node_bin = SmitharnessEngineAdapter._resolve_node(cfg)
        if cfg.tools.smitharness_engine:
            p = Path(cfg.tools.smitharness_engine).expanduser()
            if p.exists():
                if p.suffix in (".js", ".mjs") and node_bin:
                    return [node_bin, str(p)], str(p)
                return [str(p)], str(p)
        repo_cli = cfg.engine_dir / "dist" / "cli" / "index.js"
        if repo_cli.exists() and node_bin:
            return [node_bin, str(repo_cli)], str(repo_cli)
        on_path = shutil.which("smitharness-engine")
        if on_path:
            return [on_path], on_path
        return [], ""

    def probe(self, cfg: "AgentConfig") -> EngineCapability:
        cmd, _ = self._resolve_cli(cfg)
        if not cmd:
            return EngineCapability(available=False)
        try:
            res = subprocess.run([*cmd, "introspect"], capture_output=True, text=True, timeout=15, env=sanitized_env())
            if res.returncode == 0:
                data = json.loads(res.stdout)
                return EngineCapability(
                    available=True,
                    version=str(data.get("version") or "0.1.0"),
                    platforms=["web"],
                )
        except Exception:
            pass
        return EngineCapability(available=False)

    def skills_for_discipline(self, discipline: str) -> list[str]:
        mapping = {
            "product": ["smitharness-engine-core"],
            "tech": ["smitharness-engine-core"],
            "blender_3d": ["blender-pbr-asset"],
            "audio": ["procedural-audio"],
            "ui": ["smitharness-engine-ui"],
            "engine_dev": ["smitharness-engine-core", "smitharness-engine-ui"],
            "godot_dev": ["smitharness-engine-core", "smitharness-engine-ui"],
            "qa": ["smitharness-engine-qa"],
        }
        return mapping.get(discipline, ["smitharness-engine-core"])

    def reflect_skill_names(self) -> list[str]:
        return [
            "smitharness-engine-core",
            "smitharness-engine-ui",
            "smitharness-engine-qa",
            "blender-pbr-asset",
            "procedural-audio",
        ]

    def planner_rules(self) -> str:
        return (
            "Target Engine: Smitharness Engine (@smitharness/engine — Unified 2D/3D/2.5D AI-Native TypeScript Engine).\n"
            "- Author worlds, prefabs, UI screens, and asset manifests as clean OFPA JSON files (one file per prefab/world/ui screen) and strict TypeScript ECS systems under `game/src/systems/`.\n"
            "- Never import raw `three` or `@dimforge/rapier*` inside gameplay code; only use `@smitharness/engine` narrow APIs.\n"
            "- Use discipline='engine_dev' for gameplay systems, worlds, and prefabs; 'ui' for declarative `game/ui/*.ui.json` screens; 'blender_3d' / 'audio' for 3D GLB & audio assets.\n"
            "- Extend deterministic headless tests under `game/tests/` and semantic assertions (`click_ui`, `assert_state`, `debug_screenshot`) in `.smitharness/qa_script.json`."
        )

    def prompt_rules(self, cfg: "AgentConfig", repo_dir: Path) -> str:
        cmd, cli_path = self._resolve_cli(cfg)
        introspect_snippet = ""
        if cmd:
            try:
                res = subprocess.run([*cmd, "introspect"], capture_output=True, text=True, timeout=10, env=sanitized_env())
                if res.returncode == 0 and res.stdout.strip():
                    introspect_snippet = f"\n- Engine Introspect Manifest:\n```json\n{res.stdout.strip()[:2800]}\n```"
            except Exception:
                pass
        return (
            f"- Game Engine: **Smitharness Engine** (2D/3D/2.5D Unified AI-Native TypeScript Engine; CLI: `{cli_path or 'smitharness-engine'}`)\n"
            f"- Mirror 3D GLB assets to `{self.asset_models_rel}/` and audio clips to `{self.asset_audio_rel}/` and register them in `game/assets.manifest.json`.\n"
            f"- Keep all specs valid against Zod schemas (`game/engine.config.json`, `game/worlds/*.world.json`, `game/prefabs/*.prefab.json`, `game/ui/*.ui.json`).\n"
            f"- Validate statically & run headless deterministic physics tests before finishing: `smitharness-tool engine-verify --repo .`"
            f"{introspect_snippet}"
        )

    def validate_audio_meta(self, mirrored_audio: Path) -> list[str]:
        # Smitharness Engine uses declarative game/assets.manifest.json instead of hidden .import files
        return []

    @staticmethod
    def _parse_json_output(text: str) -> dict[str, Any]:
        text = text.strip()
        if not text:
            return {}
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            # Find last JSON object block if preceding logs were printed
            start = text.rfind("\n{")
            if start >= 0:
                try:
                    return json.loads(text[start + 1 :])
                except json.JSONDecodeError:
                    pass
        return {}

    def verify_project(self, cfg: "AgentConfig", repo_dir: Path, timeout_sec: int = 180) -> EngineVerifyResult:
        cmd, _ = self._resolve_cli(cfg)
        if not cmd:
            return EngineVerifyResult(
                passed=False,
                import_ok=False,
                tests_ok=False,
                engine=self.engine_id,
                errors=["smitharness-engine CLI not found (run `pnpm build` in engine/)"],
            )
        self._ensure_game_node_modules(cfg, repo_dir)
        env = sanitized_env()
        errors: list[str] = []

        # 1. Static schema, asset linker & TypeScript typecheck
        chk = subprocess.run([*cmd, "check", "--repo", str(repo_dir)], capture_output=True, text=True, timeout=timeout_sec, env=env)
        chk_data = self._parse_json_output(chk.stdout)
        import_ok = chk.returncode == 0 and bool(chk_data.get("passed", False))
        for issue in chk_data.get("issues") or []:
            errors.append(f"[{issue.get('code', 'CHECK')}] {issue.get('file', '')}: {issue.get('message', '')}")
        if chk.returncode != 0 and not errors:
            errors.append(f"smitharness-engine check exited {chk.returncode}: {chk.stderr.strip()[:400]}")

        # 2. Headless deterministic simulation tests
        tst = subprocess.run([*cmd, "test", "--repo", str(repo_dir)], capture_output=True, text=True, timeout=timeout_sec, env=env)
        tst_data = self._parse_json_output(tst.stdout)
        tests_ok = tst.returncode == 0 and bool(tst_data.get("passed", False))
        for err in tst_data.get("errors") or []:
            errors.append(str(err))
        if tst.returncode != 0 and not (tst_data.get("errors")):
            errors.append(f"smitharness-engine test exited {tst.returncode}: {tst.stderr.strip()[:400]}")

        return EngineVerifyResult(
            passed=import_ok and tests_ok and len(errors) == 0,
            import_ok=import_ok,
            tests_ok=tests_ok,
            engine=self.engine_id,
            test_details=tst_data.get("testDetails") or {},
            errors=errors[:30],
        )

    def export_build(
        self,
        cfg: "AgentConfig",
        repo_dir: Path,
        out_dir: Path,
        timeout_sec: int = 300,
        target_platform: str = "",
    ) -> EngineExportResult:
        cmd, _ = self._resolve_cli(cfg)
        if not cmd:
            return EngineExportResult(
                passed=False,
                engine=self.engine_id,
                errors=["smitharness-engine CLI not found"],
            )
        self._ensure_game_node_modules(cfg, repo_dir)
        bld = subprocess.run(
            [*cmd, "build", "--repo", str(repo_dir), "--out", str(out_dir)],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            env=sanitized_env(),
        )
        data = self._parse_json_output(bld.stdout)
        errors = [str(e) for e in (data.get("errors") or [])]
        if bld.returncode != 0 and not errors:
            errors.append(f"smitharness-engine build exited {bld.returncode}: {bld.stderr.strip()[:400]}")
        return EngineExportResult(
            passed=bld.returncode == 0 and bool(data.get("passed", False)),
            engine=self.engine_id,
            zip_path=str(data.get("zip_path") or ""),
            web_dir=str(data.get("web_dir") or ""),
            bundle_mb=float(data.get("bundle_mb") or 0.0),
            file_count=int(data.get("file_count") or 0),
            errors=errors,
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
