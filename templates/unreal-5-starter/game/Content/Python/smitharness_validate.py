"""Headless UnrealEditor-Cmd asset & reference validator emitting SMITHARNESS_UE_VALIDATE_JSON."""

from __future__ import annotations

import json
import sys

import unreal  # type: ignore


def main() -> int:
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
    print("SMITHARNESS_UE_VALIDATE_JSON:" + json.dumps(report))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
