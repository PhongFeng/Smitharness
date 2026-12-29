from __future__ import annotations

import platform
from pathlib import Path
from typing import TYPE_CHECKING

from smitharness.engines.base import EngineCapability, EngineExportResult, EngineVerifyResult, WorkspaceMode

if TYPE_CHECKING:
    from smitharness.config import AgentConfig
    from smitharness.harness.web_qa import WebQAResult


class UnrealEngineAdapter:
    """Extensible Unreal Engine 5.9+ adapter slot (probe + persistent workspace contract; full RunUAT/MCP packaging in SPEC-005)."""

    engine_id: str = "unreal"
    display_name: str = "Unreal Engine 5.9"
    workspace_mode: WorkspaceMode = "persistent"
    template_name: str = "unreal-5-starter"
    project_marker: str = "game/Game.uproject"
    asset_models_rel: str = "game/Content/Models"
    asset_audio_rel: str = "game/Content/Audio"
    bootstrap_placeholders: tuple[str, ...] = ("README.md", "docs/product/gdd.md")

    def probe(self, cfg: "AgentConfig") -> EngineCapability:
        root_str = (cfg.tools.unreal_root or "").strip()
        if not root_str:
            return EngineCapability(available=False)
        root = Path(root_str).expanduser()
        sys_name = platform.system().lower()
        if sys_name == "windows":
            editor_cmd = root / "Engine" / "Binaries" / "Win64" / "UnrealEditor-Cmd.exe"
            uat = root / "Engine" / "Build" / "BatchFiles" / "RunUAT.bat"
            plats = ["win64"]
        elif sys_name == "darwin":
            editor_cmd = root / "Engine" / "Binaries" / "Mac" / "UnrealEditor-Cmd"
            uat = root / "Engine" / "Build" / "BatchFiles" / "RunUAT.sh"
            plats = ["macos"]
        else:
            editor_cmd = root / "Engine" / "Binaries" / "Linux" / "UnrealEditor-Cmd"
            uat = root / "Engine" / "Build" / "BatchFiles" / "RunUAT.sh"
            plats = ["linux"]

        if not (editor_cmd.exists() and uat.exists()):
            return EngineCapability(available=False)
        mcp_plugin = root / "Engine" / "Plugins" / "Experimental" / "ModelContextProtocol"
        return EngineCapability(
            available=True,
            version=root.name,
            platforms=plats,
            mcp_ready=mcp_plugin.exists(),
        )

    def skills_for_discipline(self, discipline: str) -> list[str]:
        mapping = {
            "blender_3d": ["blender-pbr-asset"],
            "audio": ["procedural-audio"],
        }
        return mapping.get(discipline, [])

    def reflect_skill_names(self) -> list[str]:
        return ["blender-pbr-asset", "procedural-audio"]

    def planner_rules(self) -> str:
        return (
            "Target Engine: Unreal Engine 5.9+ (Multi-platform native build, non-Web).\n"
            "- Prefer C++ source files and Python Editor scripts over monolithic binary Blueprints; enable OFPA for maps.\n"
            "- Use discipline='engine_dev' for C++/Unreal integration."
        )

    def prompt_rules(self, cfg: "AgentConfig", repo_dir: Path) -> str:
        return (
            f"- Game Engine: Unreal Engine 5.9+ (`{cfg.tools.unreal_root}`)\n"
            "- Author core gameplay in C++ and editor automation in Python (`Unreal MCP` when live)."
        )

    def validate_audio_meta(self, mirrored_audio: Path) -> list[str]:
        return []

    def verify_project(self, cfg: "AgentConfig", repo_dir: Path, timeout_sec: int = 180) -> EngineVerifyResult:
        return EngineVerifyResult(
            passed=False,
            import_ok=False,
            tests_ok=False,
            engine=self.engine_id,
            errors=["Unreal Engine headless Automation/BuildCookRun pipeline is scheduled for SPEC-005"],
        )

    def export_build(
        self,
        cfg: "AgentConfig",
        repo_dir: Path,
        out_dir: Path,
        timeout_sec: int = 300,
    ) -> EngineExportResult:
        return EngineExportResult(
            passed=False,
            engine=self.engine_id,
            errors=["Unreal Engine multi-platform packaging (RunUAT + object storage) is scheduled for SPEC-005"],
        )

    def run_runtime_qa(
        self,
        cfg: "AgentConfig",
        export_res: EngineExportResult,
        repo_dir: Path,
        out_dir: Path,
    ) -> "WebQAResult | None":
        return None
