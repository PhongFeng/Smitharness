from __future__ import annotations

from pathlib import Path

from smitharness.engines.base import EngineAdapter
from smitharness.engines.godot import GodotEngineAdapter
from smitharness.engines.smitharness_engine import SmitharnessEngineAdapter
from smitharness.engines.unreal import UnrealEngineAdapter

_REGISTRY: dict[str, EngineAdapter] = {
    "godot": GodotEngineAdapter(),
    "smitharness": SmitharnessEngineAdapter(),
    "unreal": UnrealEngineAdapter(),
}


def all_engine_adapters() -> dict[str, EngineAdapter]:
    return dict(_REGISTRY)


def get_engine_adapter(engine_id: str | None) -> EngineAdapter:
    key = (engine_id or "godot").strip().lower()
    if key not in _REGISTRY:
        supported = ", ".join(sorted(_REGISTRY.keys()))
        raise ValueError(f"Unsupported engine '{engine_id}' (supported: {supported})")
    return _REGISTRY[key]


def detect_repo_engine(repo_dir: Path) -> str | None:
    if (repo_dir / "game" / "engine.config.json").exists():
        return "smitharness"
    if (repo_dir / "game" / "project.godot").exists():
        return "godot"
    game_dir = repo_dir / "game"
    if game_dir.exists() and any(game_dir.glob("*.uproject")):
        return "unreal"
    return None
