"""Unreal Engine 5.9 official MCP custom Python Toolset for Smitharness."""

from __future__ import annotations

import json
from pathlib import Path

try:
    import unreal  # type: ignore
except ImportError:  # pragma: no cover - loaded inside Unreal Editor only
    unreal = None


def _validate_assets_impl() -> dict:
    issues: list[str] = []
    asset_registry = unreal.AssetRegistryHelpers.get_asset_registry()
    assets = asset_registry.get_assets_by_path("/Game", recursive=True)
    for asset_data in assets:
        pkg = str(asset_data.package_name)
        deps = asset_registry.get_dependencies(asset_data.package_name, unreal.AssetRegistryDependencyOptions())
        for dep in deps or []:
            dep_str = str(dep)
            if dep_str.startswith("/Game/") and not unreal.EditorAssetLibrary.does_asset_exist(dep_str):
                issues.append(f"Broken reference: {pkg} -> {dep_str}")
    return {"passed": len(issues) == 0, "checked_assets": len(assets), "issues": issues[:30]}


def _import_glb_impl(src_glb: str, dest_content_path: str = "/Game/Models") -> dict:
    src = Path(src_glb).resolve()
    if not src.exists():
        return {"ok": False, "error": f"GLB not found: {src}"}
    task = unreal.AssetImportTask()
    task.filename = str(src)
    task.destination_path = dest_content_path
    task.automated = True
    task.replace_existing = True
    task.save = True
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    return {"ok": True, "imported": [str(p) for p in (task.imported_object_paths or [])]}


if unreal is not None and hasattr(unreal, "ToolsetDefinition"):
    try:
        from toolset_registry import tool_call
        from toolset_registry.registration import Registration

        @unreal.uclass()
        class SmitharnessToolset(unreal.ToolsetDefinition):
            """Smitharness project-specific asset validation and PBR GLB Interchange import tools."""

            @tool_call(mode=unreal.ToolAccessMode.READ)
            @staticmethod
            def validate_project_assets() -> str:
                """Scan /Game for broken asset references and return JSON report."""
                return json.dumps(_validate_assets_impl())

            @tool_call(mode=unreal.ToolAccessMode.WRITE)
            @staticmethod
            def import_pbr_glb(src_glb: str, dest_content_path: str = "/Game/Models") -> str:
                """Import a Blender 5.3 PBR .glb asset into /Game via Unreal Interchange."""
                return json.dumps(_import_glb_impl(src_glb, dest_content_path))

        _smitharness_registration = Registration([SmitharnessToolset])
        _smitharness_registration.register()
    except Exception as exc:  # pragma: no cover
        unreal.log_warning(f"SmitharnessToolset registration skipped: {exc}")
