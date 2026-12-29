from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Protocol

if TYPE_CHECKING:
    from smitharness.config import AgentConfig
    from smitharness.harness.web_qa import WebQAResult


WorkspaceMode = Literal["worktree", "persistent"]


@dataclass
class EngineCapability:
    available: bool
    version: str = ""
    platforms: list[str] = field(default_factory=list)
    mcp_ready: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "version": self.version,
            "platforms": self.platforms,
            "mcp_ready": self.mcp_ready,
        }


@dataclass
class EngineVerifyResult:
    passed: bool
    import_ok: bool
    tests_ok: bool
    engine: str = "godot"
    test_details: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "engine": self.engine,
            "passed": self.passed,
            "import_ok": self.import_ok,
            "tests_ok": self.tests_ok,
            "test_details": self.test_details,
            "errors": self.errors,
        }


@dataclass
class EngineExportResult:
    passed: bool
    engine: str = "godot"
    zip_path: str = ""
    web_dir: str = ""
    bundle_mb: float = 0.0
    file_count: int = 0
    deliverables: list[dict[str, Any]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "engine": self.engine,
            "passed": self.passed,
            "zip_path": self.zip_path,
            "web_dir": self.web_dir,
            "bundle_mb": round(self.bundle_mb, 2),
            "file_count": self.file_count,
            "deliverables": self.deliverables,
            "errors": self.errors,
        }


class EngineAdapter(Protocol):
    engine_id: str
    display_name: str
    workspace_mode: WorkspaceMode
    template_name: str
    project_marker: str
    asset_models_rel: str
    asset_audio_rel: str
    bootstrap_placeholders: tuple[str, ...]

    def probe(self, cfg: "AgentConfig") -> EngineCapability: ...

    def skills_for_discipline(self, discipline: str) -> list[str]: ...

    def reflect_skill_names(self) -> list[str]: ...

    def planner_rules(self) -> str: ...

    def prompt_rules(self, cfg: "AgentConfig", repo_dir: Path) -> str: ...

    def validate_audio_meta(self, mirrored_audio: Path) -> list[str]: ...

    def verify_project(self, cfg: "AgentConfig", repo_dir: Path, timeout_sec: int = 180) -> EngineVerifyResult: ...

    def export_build(
        self,
        cfg: "AgentConfig",
        repo_dir: Path,
        out_dir: Path,
        timeout_sec: int = 300,
        target_platform: str = "",
    ) -> EngineExportResult: ...

    def run_runtime_qa(
        self,
        cfg: "AgentConfig",
        export_res: EngineExportResult,
        repo_dir: Path,
        out_dir: Path,
    ) -> "WebQAResult | None": ...
