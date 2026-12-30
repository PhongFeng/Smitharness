---
name: unreal-mcp-workflow
version: 1
description: Working safely with Unreal Engine 5.9 official Model Context Protocol (MCP) server, ToolsetRegistry toolsets, and SmitharnessToolset.
---

# Unreal Engine 5.9 Official MCP Workflow Skill

## When to Use
Use whenever authoring levels, materials, PCG graphs, Niagara FX, Sequencer cameras, or importing Blender 5.3 PBR `.glb` assets through the live UE 5.9 MCP server (`http://127.0.0.1:8000/mcp`, launched with `-ModelContextProtocolStartServer -ModelContextProtocolPort=8000`).

## Non-Negotiable Rules
1. **Discover Toolsets Before Calling**: UE 5.9 MCP defaults to tool-search mode (`list_toolsets`, `describe_toolsets`, `describe_tools`, `call_tool`). Always discover and inspect tool signatures (`EditorToolset`, `BlueprintToolsets`, `AutomationTestToolset`, `SceneCaptureToolset`, `SmitharnessToolset`) before mutating assets.
2. **Reproducible Python Automation**: Put reusable import, level assembly, and QA camera setup scripts in `game/Content/Python/` so builds remain reproducible headlessly even when the live Editor is closed.
3. **Use `SmitharnessToolset` & Interchange**: Import `.glb` models via `import_pbr_glb` (Interchange framework) and run `validate_project_assets` before saving packages so zero broken `/Game/` references enter Git.
4. **Clean Package Saves**: Explicitly save modified assets (`unreal.EditorLoadingAndSavingUtils.save_dirty_packages(...)`) before handing off to Smitharness headless verification.
5. **Graceful Headless Fallback**: If live MCP is unavailable on a node, perform changes purely via C++ source files and `Content/Python/` headless scripts and verify with `smitharness-tool engine-verify --repo .`.
