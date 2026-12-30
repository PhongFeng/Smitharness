from __future__ import annotations

from pathlib import Path
from typing import Any

from smitharness.engines import get_engine_adapter


# Legacy lookup preserved for callers inspecting default Godot discipline mapping
DISCIPLINE_SKILLS: dict[str, list[str]] = {
    "product": ["godot-3d-architecture"],
    "tech": ["godot-3d-architecture"],
    "blender_3d": ["blender-pbr-asset"],
    "audio": ["procedural-audio"],
    "ui": ["godot-ui-hud"],
    "godot_dev": ["godot-3d-architecture", "godot-ui-hud"],
    "engine_dev": ["godot-3d-architecture", "godot-ui-hud"],
    "qa": ["godot-3d-qa"],
}


def _read_bounded(path: Path, max_chars: int = 4000) -> str:
    if not path.exists() or not path.is_file():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace").strip()
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "\n... [truncated]"


def read_repo_context(repo_dir: Path) -> dict[str, Any]:
    """Read compact project docs, manifests, and memory for Observe/Plan/Execute/Reflect."""
    docs: dict[str, str] = {}
    for rel in (
        "docs/product/gdd.md",
        "docs/product/art-bible.md",
        "docs/product/audio-bible.md",
        "docs/product/rrc.md",
        "docs/tech/architecture.md",
        "docs/tech/budgets.yaml",
        "art/manifest.yaml",
        "audio/manifest.yaml",
        "ui/spec.md",
        "game/engine.config.json",
        "game/assets.manifest.json",
    ):
        content = _read_bounded(repo_dir / rel, max_chars=3000)
        if content:
            docs[rel] = content

    memory_md = _read_bounded(repo_dir / ".smitharness/memory.md", max_chars=4000)
    lessons_tail = ""
    lessons_file = repo_dir / ".smitharness/lessons.jsonl"
    if lessons_file.exists():
        lines = [ln for ln in lessons_file.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
        lessons_tail = "\n".join(lines[-15:])

    return {
        "docs": docs,
        "memory_md": memory_md,
        "recent_lessons": lessons_tail,
    }


def load_skill_text(skills_dir: Path, repo_dir: Path, discipline: str, engine: str = "godot") -> str:
    """Load versioned SKILL.md files (project override in .smitharness/skills takes precedence)."""
    adapter = get_engine_adapter(engine)
    skill_names = adapter.skills_for_discipline(discipline)
    chunks: list[str] = []
    for name in skill_names:
        proj_override = repo_dir / ".smitharness" / "skills" / name / "SKILL.md"
        builtin = skills_dir / name / "SKILL.md"
        chosen = proj_override if proj_override.exists() else builtin
        if chosen.exists():
            chunks.append(f"### Skill: {name}\n{_read_bounded(chosen, max_chars=5000)}")
    return "\n\n".join(chunks)


def assemble_task_prompt(
    *,
    repo_dir: Path,
    skills_dir: Path,
    task: dict[str, Any],
    tools_hint: dict[str, Any],
    engine: str = "godot",
    engine_prompt_rules: str = "",
) -> str:
    """Assemble a concise, high-signal, bounded-context prompt for a first-class subagent CLI."""
    adapter = get_engine_adapter(engine)
    ctx = read_repo_context(repo_dir)
    discipline = str(task.get("discipline") or "engine_dev")
    skill_block = load_skill_text(skills_dir, repo_dir, discipline, engine=adapter.engine_id)
    criteria = task.get("acceptance_criteria") or []
    criteria_md = "\n".join(f"- {c}" for c in criteria) if criteria else "- Pass automated discipline harness verification."
    docs_block = "\n\n".join(f"#### {k}\n{v}" for k, v in ctx["docs"].items())

    models_mirror = adapter.asset_models_rel
    audio_mirror = adapter.asset_audio_rel
    engine_section = engine_prompt_rules or f"- Game Engine: {adapter.display_name} (`{adapter.engine_id}`)"
    blender_mcp_port = tools_hint.get("blender_mcp_port", 9876)
    if tools_hint.get("blender_mcp_live"):
        blender_mcp_line = (
            f"- **Blender MCP Server (`blender`)**: Live on-demand `ahujasid/mcp-for-blender` connected to Blender 5.3 on `localhost:{blender_mcp_port}` "
            "(`get_scene_info`, `execute_blender_code`, `get_viewport_screenshot`, etc.) — use for interactive 3D modeling, UV, PBR shaders, Armature rigging, animation, and viewport screenshot inspection."
        )
    else:
        blender_mcp_line = (
            "- **Blender Automation**: Use headless `Blender --background` bpy scripts and `smitharness-media` (live Blender MCP is launched on-demand only during `blender_3d` tasks)."
        )

    return f"""You are working as a specialist subagent inside a Smitharness {adapter.display_name} game repository.
Work ONLY inside the current working directory. Do NOT push to git remote or switch branches (Smitharness Merge Queue handles merging and pushing).

## Task
- Title: {task.get('title')}
- Engine: {adapter.display_name} (`{adapter.engine_id}`)
- Discipline: {discipline}
- Instructions:
{task.get('instructions')}

## Acceptance Criteria
{criteria_md}

## Target Engine Toolchain & Constraints
{engine_section}

## Shared Multimodal Art, Audio & Verification Toolchain (Available on this compute node)
- Blender 5.3 binary: `{tools_hint.get('blender', '')}`
{blender_mcp_line}
- **Blender Specialist Skills (`arjun988/blender-skills`)**: 96 specialist skills installed (`~/.smitharness/vendor/blender-skills/SKILLS_GUIDE.md`).
- **Local Apple Silicon AI Multimodal Media CLI**: `{tools_hint.get('media_cli', 'smitharness-media')}` (engines ready: `{tools_hint.get('media_engines', {})}`)
  - Generate real looping AI BGM (.ogg) via local ACE-Step 1.5: `smitharness-media audio-music --prompt "<style>" --bpm 132 --duration 20 --out audio/exports/<name>.ogg --mirror {audio_mirror}/<name>.ogg`
  - Generate real Foley/SFX (.wav) via local TangoFlux 515M: `smitharness-media audio-sfx --prompt "<sound description>" --duration 2.5 --out audio/exports/<name>.wav --mirror {audio_mirror}/<name>.wav`
  - Generate studio concept / 2D sprite image (MLX FLUX): `smitharness-media concept-image --prompt "<asset prompt>" --out art/concepts/<name>.png`
  - Image-to-3D PBR mesh (Hunyuan3D-2.1-mlx): `smitharness-media mesh-gen --image art/concepts/<name>.png --out art/raw/<name>_raw.glb`
  - Blender auto-decimate, ground (Z=0), UV & AO PBR optimize: `smitharness-media mesh-optimize --in art/raw/<name>_raw.glb --out art/exports/<name>.glb --mirror {models_mirror}/<name>.glb --target-tris 4500 --height-m 3.0`
  - Search & retarget local mocap BVH clips onto humanoid rig: `smitharness-media motion-search --query "sprint"` / `smitharness-media motion-retarget --rig art/exports/athlete_rig.glb --bvh <clip_id> --action RunSprint --out art/exports/athlete_rig.glb --mirror {models_mirror}/athlete_rig.glb`
- Smitharness verification CLI: `{tools_hint.get('harness_cli', 'smitharness-tool')}`
  - Validate 3D GLB, render 4-angle preview & 8-frame animation contact sheets: `smitharness-tool blender-verify --repo . --glb art/exports/<name>.glb`
  - Validate audio (.wav & .ogg) loudness/clipping & render spectrograms: `smitharness-tool audio-verify --repo .`
  - Validate engine project & automated tests: `smitharness-tool engine-verify --repo .`

## Active Skills
{skill_block}

## Project Memory (.smitharness/memory.md)
{ctx['memory_md'] or '(No project memory recorded yet.)'}

## Recent Project Lessons (.smitharness/lessons.jsonl)
{ctx['recent_lessons'] or '(None yet.)'}

## Current Repository Documents Snapshot
{docs_block or '(Starter repository.)'}

## Required Handoff Rules
1. Update the relevant manifest (`art/manifest.yaml`, `audio/manifest.yaml`, `game/assets.manifest.json`, or `docs/`) whenever you add or modify assets/systems.
2. Follow the active engine skills and performance/bundle budgets strictly.
3. Run local validation commands before finishing so your changes pass the automated Harness gate cleanly.
4. End with a concise summary of created/updated files and verification results.
"""
