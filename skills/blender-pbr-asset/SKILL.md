---
name: blender-pbr-asset
version: 3
description: Interactive Blender 5.3 MCP (ahujasid/mcp-for-blender) + 96 specialist Blender skills (arjun988/blender-skills) + Git-reproducible PBR, rigging, animation, and GLB export workflow.
---

# Blender 5.3 MCP + Specialist Skills Production Pipeline

## When to Use
Use whenever creating or refining 3D models, props, characters, environments, PBR materials, armatures/skinning, or animations.

## Step 1: Route via `arjun988/blender-skills`
96 specialist skills are pre-installed for your CLI (full catalog: `~/.smitharness/vendor/blender-skills/SKILLS_GUIDE.md`).
- Always consult **`blender-director`** first to compose the right specialist chain:
  - Props / Hard-Surface: `blender-director` -> `hard-surface` -> `uv-workflow` -> `materials` -> `asset-optimization` -> `export-pipeline`
  - Characters / Rigging / Animation: `blender-director` -> `retopology` -> `uv-workflow` -> `materials` -> `rigging` -> `animation` -> `export-pipeline`
  - Reference Matching: `blender-director` -> `reference-image-match`

## Step 2: Drive Live Blender 5.3 via `blender` MCP
The `blender` MCP server (`ahujasid/mcp-for-blender`, connected to live Blender 5.3 on `localhost:9876`) is enabled for interactive work:
1. Inspect scene state (`get_scene_info`) and reset cleanly for each standalone asset (`bpy.ops.wm.read_factory_settings(use_empty=True)` inside `execute_blender_code`).
2. Build clean geometry at real-world scale (1 unit = 1 meter, resting on `Z=0`), unwrap UVs (`TEXCOORD_0`), and build PBR `Principled BSDF` materials (Blender 5.3 enables material node trees automatically; avoid deprecated `mat.use_nodes = True`).
3. For rigged/animated assets: build clear Armature hierarchy (`Root`, `Spine`, `Head`, etc.), bind with `ARMATURE_AUTO` or explicit deterministic vertex groups, keyframe Pose bones cleanly at 24/30 fps, name every Action (`Idle`, `Walk`, `Attack`), and push multi-clip Actions onto NLA Tracks.
4. Use **`get_viewport_screenshot`** during iteration to visually inspect silhouette, proportions, materials, and poses, refining until visually crisp.

## Step 3: Export `.glb` & Persist Reproducible Sources in Git
1. Save the final reproducible Python script to `art/blender/<asset_name>.py` (and optionally save `.blend` when helpful) so any future milestone can re-run or tweak the asset deterministically.
2. Export `.glb` for Godot 4 WebGL (`gl_compatibility`):
   - Static props: `export_format='GLB', export_yup=True, export_apply=True, export_materials='EXPORT'`
   - Rigged/skinned meshes: **MUST** use `export_apply=False, export_animations=True` so `Skeleton3D` skinning weights & animations survive export!
3. Save `.glb` to both `art/exports/<asset_name>.glb` and `game/assets/models/<asset_name>.glb` (byte-identical), and update `art/manifest.yaml`.

## Step 4: Mandatory Verification Gate
```bash
smitharness-tool blender-verify --repo . --glb art/exports/<asset_name>.glb
```
Confirm `passed: true`, triangles within budget (<= 12,000 hero / <= 5,000 prop; hard gate 25,000 unless overridden in `.smitharness/asset_budgets.json`), UV + PBR present, `has_skinning: true` on all rigged assets (`JOINTS_0` + `WEIGHTS_0` verified), expected `animations` listed, byte-identical mirror at `game/assets/models/<asset_name>.glb`, and 4-angle preview rendered in `art/previews/<asset_name>.png`.
