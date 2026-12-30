from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field


class BrainConfig(BaseModel):
    """Selects how the Smitharness kernel performs planning, review, and reflection."""

    provider: Literal["cli", "openai_compatible"] = "cli"
    default_cli_agent: Literal["codex", "qoder-cn", "antigravity", "claude-code"] = "codex"
    # Reserved for standard OpenAI-compatible LLM API driving
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-5"
    api_key_env: str = "OPENAI_API_KEY"
    max_steps: int = 8


class ToolsConfig(BaseModel):
    godot: str = "/Applications/Godot.app/Contents/MacOS/Godot"
    blender: str = "/Applications/Blender.app/Contents/MacOS/Blender"
    blender_mcp_port: int = 9876
    enable_blender_live_mcp: bool = True
    chrome: str = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    node: str = ""
    pnpm: str = ""
    smitharness_engine: str = ""
    unreal_root: str = ""
    codex: str = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"
    qoder_cn: str = str(Path.home() / ".local/bin/qoderclicn")
    qoder_cn_model: str = ""
    antigravity: str = str(Path.home() / ".local/bin/agy")
    claude_code: str = str(Path.home() / ".local/bin/claude")


class GitHubConfig(BaseModel):
    owner: str = "PhongFeng"
    token_file: str = str(Path.home() / ".smitharness/github.token")
    ssh_key: str = str(Path.home() / ".ssh/smitharness_github")
    visibility: Literal["private", "public"] = "private"


class MediaConfig(BaseModel):
    """Isolated local Apple Silicon AI media generation environments & motion library."""

    music_env: str = str(Path.home() / ".smitharness/media_envs/audio-music")
    sfx_env: str = str(Path.home() / ".smitharness/media_envs/audio-sfx")
    gen3d_env: str = str(Path.home() / ".smitharness/media_envs/gen-3d")
    vendor_dir: str = str(Path.home() / ".smitharness/vendor")
    motion_library_dir: str = str(Path.home() / ".smitharness/motion_library")
    lock_file: str = str(Path.home() / ".smitharness/media.lock")
    enable_aesthetic_critic: bool = True


class UnrealConfig(BaseModel):
    """Unreal Engine 5.9+ multi-platform native packaging & official MCP settings."""

    engine_root: str = ""
    ddc_dir: str = str(Path.home() / ".smitharness/ue_ddc")
    mcp_port: int = 8000
    enable_live_mcp: bool = True
    platforms: list[str] = Field(default_factory=list)
    build_config: Literal["Development", "Shipping"] = "Development"
    qa_video_sec: int = 25


class AgentConfig(BaseModel):
    server_url: str = "https://smitharness.agentrib.com"
    server_interface: str = ""  # e.g. "en1" on macOS when VPN is active
    token_file: str = str(Path.home() / ".smitharness/node.token")
    state_dir: str = str(Path.home() / ".smitharness")
    repo_root: str = ""  # Path to Smitharness repo (for templates/ & skills/)
    poll_interval_sec: float = 3.0
    heartbeat_interval_sec: float = 15.0
    task_timeout_sec: int = 3600
    brain: BrainConfig = Field(default_factory=BrainConfig)
    tools: ToolsConfig = Field(default_factory=ToolsConfig)
    github: GitHubConfig = Field(default_factory=GitHubConfig)
    media: MediaConfig = Field(default_factory=MediaConfig)
    unreal: UnrealConfig = Field(default_factory=UnrealConfig)

    @property
    def state_path(self) -> Path:
        return Path(os.path.expanduser(self.state_dir)).resolve()

    @property
    def projects_dir(self) -> Path:
        return self.state_path / "projects"

    @property
    def worktrees_dir(self) -> Path:
        return self.state_path / "worktrees"

    @property
    def traces_dir(self) -> Path:
        return self.state_path / "traces"

    @property
    def knowledge_dir(self) -> Path:
        return self.state_path / "knowledge"

    @property
    def skills_dir(self) -> Path:
        if self.repo_root:
            p = Path(os.path.expanduser(self.repo_root)).resolve() / "skills"
            if p.exists():
                return p
        return Path(__file__).resolve().parents[2] / "skills"

    @property
    def engine_dir(self) -> Path:
        if self.repo_root:
            p = Path(os.path.expanduser(self.repo_root)).resolve() / "engine"
            if p.exists():
                return p
        return Path(__file__).resolve().parents[2] / "engine"

    @property
    def templates_dir(self) -> Path:
        if self.repo_root:
            p = Path(os.path.expanduser(self.repo_root)).resolve() / "templates"
            if p.exists():
                return p
        return Path(__file__).resolve().parents[2] / "templates"

    def template_dir_for(self, template_name: str) -> Path:
        return self.templates_dir / template_name

    @property
    def template_dir(self) -> Path:
        return self.template_dir_for("godot-3d-starter")

    def read_node_token(self) -> str:
        p = Path(os.path.expanduser(self.token_file))
        return p.read_text(encoding="utf-8").strip()

    def read_github_token(self) -> str:
        env_tok = os.environ.get("SMITHARNESS_GITHUB_TOKEN", "").strip()
        if env_tok:
            return env_tok
        p = Path(os.path.expanduser(self.github.token_file))
        if p.exists():
            return p.read_text(encoding="utf-8").strip()
        return ""

    @classmethod
    def load(cls, path: str | Path) -> "AgentConfig":
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        return cls.model_validate(raw)
