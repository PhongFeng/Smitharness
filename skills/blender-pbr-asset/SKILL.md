---
name: blender-pbr-asset
version: 4
description: Hybrid AI-to-3D PBR pipeline (mflux concept image + Hunyuan3D-2.1-mlx + Blender 5.3 MCP decimate/UV/AO bake) plus Standard Humanoid Mocap BVH Retargeting and mandatory 8-frame Animation Contact Sheet verification.
---

# Hybrid AI-3D + Blender 5.3 MCP + Mocap Animation Pipeline

## When to Use
Use whenever creating or upgrading 3D characters, vehicles, environment landmarks, foliage, architecture, PBR materials, armatures/skinning, or character animations.

## Step 1: Choose the Right Production Track
Check local engines first (`smitharness-media status`) and consult `blender-director` from `arjun988/blender-skills` (`~/.smitharness/vendor/blender-skills/SKILLS_GUIDE.md`).

### Track A — Organic, Architectural & Rich Environment Props (AI Image -> 3D PBR -> Blender Optimize)
Avoid building trees, rocks, cliffs, buildings, tents, or lighthouses out of raw untextured Blender cubes!
1. Generate a clean isolated studio concept reference with local MLX FLUX:
   ```bash
   smitharness-media concept-image \
     --prompt "stylized low-poly coastal lighthouse with red and white stripes on rocky base, clean isolated studio background, 3/4 view, sunlit vibrant colors, game asset" \
     --seed 11 --out art/concepts/lighthouse.png
   ```
2. Convert concept image to textured 3D mesh via local `Hunyuan3D-2.1-mlx`:
   ```bash
   smitharness-media mesh-gen --image art/concepts/lighthouse.png --out art/raw/lighthouse_raw.glb
   ```
3. Decimate to WebGL budget, ground cleanly at `Z=0`, apply UV + AO PBR depth, and mirror into Godot:
   ```bash
   smitharness-media mesh-optimize \
     --in art/raw/lighthouse_raw.glb \
     --out art/exports/lighthouse.glb \
     --mirror game/assets/models/lighthouse.glb \
     --target-tris 4500 --height-m 12.0
   ```
4. Inspect the 4-angle turntable `art/previews/lighthouse.png` and refine in live Blender 5.3 MCP (`localhost:9876`) if needed.

### Track B — Mechanical & Rigged Precision Assets (Live Blender 5.3 MCP + Procedural Textures/AO)
For vehicles with functional pivots (`road_bike.glb`) or rigged humanoid characters (`athlete_rig.glb`):
1. Drive live Blender 5.3 MCP (`get_scene_info`, `execute_blender_code`, `get_viewport_screenshot`).
2. **NEVER use flat untextured plastic colors**: enrich PBR `Principled BSDF` materials with procedural noise/roughness variation, subtle Ambient Occlusion (`ShaderNodeAmbientOcclusion` multiplied into Base Color), and beveled crisp edges.
3. Follow the **Standard Humanoid Rig Contract** (`Hips, Spine, Chest, Neck, Head, Shoulder_L/R, UpperArm_L/R, Forearm_L/R, Hand_L/R, Thigh_L/R, Shin_L/R, Foot_L/R`) so real mocap BVH clips retarget cleanly.

### Track C — Realistic Character Animations (Mocap BVH Retargeting + 8-Frame Visual Audit)
NEVER hand-code stiff `math.sin()` limb angles when real biomechanical motion clips exist!
1. Search the local mocap BVH library:
   ```bash
   smitharness-media motion-search --query "sprint"
   ```
2. Retarget real/biomechanical BVH clips directly onto your rigged GLB (in-place, seamless cyclic loop, preserving other NLA tracks):
   ```bash
   smitharness-media motion-retarget \
     --rig art/exports/athlete_rig.glb \
     --bvh run_sprint \
     --action RunSprint \
     --out art/exports/athlete_rig.glb \
     --mirror game/assets/models/athlete_rig.glb
   ```
3. For prop-constrained clips (e.g. `BikePedal`), fine-tune hand/foot contact in Blender 5.3 MCP against the actual bike grip/pedal anchors, export with **`export_apply=False, export_animations=True`**, and visually inspect the rendered **8-frame Animation Contact Sheet** (`art/previews/<asset>__<clip>_sheet.png`)!

## Step 2: Mandatory Verification Gate
```bash
smitharness-tool blender-verify --repo . --glb art/exports/<asset_name>.glb
```
Confirm:
- `passed: true`, `game_synced: true`, triangles within budget, `has_uv: true`, `has_pbr_material: true`;
- On rigged characters: `has_skinning: true`, all expected `animations` present, and **every 8-frame Animation Contact Sheet PNG** visually inspected for smooth biomechanics, zero floating/clipping, and natural limb arcs.
