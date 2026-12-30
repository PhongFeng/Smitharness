"""Headless UnrealEditor-Cmd asset & reference validator emitting SMITHARNESS_UE_VALIDATE_JSON."""

from __future__ import annotations

import json
import os
from pathlib import Path

import unreal  # type: ignore


def main() -> None:
    issues: list[str] = []
    registry = unreal.AssetRegistryHelpers.get_asset_registry()
    assets = registry.get_assets_by_path("/Game", recursive=True) or []
    for item in assets:
        pkg = str(item.package_name)
        deps = registry.get_dependencies(item.package_name, unreal.AssetRegistryDependencyOptions()) or []
        for dep in deps:
            dep_str = str(dep)
            if dep_str.startswith("/Game/") and not unreal.EditorAssetLibrary.does_asset_exist(dep_str):
                issues.append(f"Broken reference: {pkg} -> {dep_str}")

    report = {
        "passed": len(issues) == 0,
        "checked_assets": len(assets),
        "issues": issues[:30],
    }
    payload = json.dumps(report)
    out_file = os.environ.get("SMITHARNESS_UE_VALIDATE_OUT", "").strip()
    if out_file:
        Path(out_file).write_text(payload + "\n", encoding="utf-8")
    unreal.log("SMITHARNESS_UE_VALIDATE_JSON:" + payload)
    print("SMITHARNESS_UE_VALIDATE_JSON:" + payload, flush=True)
    if not report["passed"]:
        unreal.log_error("Smitharness asset validation failed: " + "; ".join(issues[:10]))


main()
