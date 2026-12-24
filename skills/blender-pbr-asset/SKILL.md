---
name: blender-pbr-asset
version: 2
description: Reproducible headless Blender 5.3 Python (bpy) pipeline for 3D modeling, UV unwrapping, PBR Metallic-Roughness materials, Armature rigging, keyframe/NLA animations, and GLB export for Godot 4.
---

# Blender 5.3 3D PBR, Rigging & Animation Skill

## When to Use
Use whenever creating or refining 3D models, props, characters, environments, PBR materials, armatures/skinning, or animations.

## Pipeline Steps
1. **Reproducible Python Generator**: Write a standalone script `art/blender/<asset_name>.py` executed headlessly via:
   ```bash
   /Applications/Blender.app/Contents/MacOS/Blender --background --factory-startup --python art/blender/<asset_name>.py
   ```
2. **Clean Geometry & Scale**:
   - Start with `bpy.ops.wm.read_factory_settings(use_empty=True)`.
   - Real-world scale (1 Blender unit = 1 meter), object resting cleanly on `Z=0` with origin at base or logical pivot, apply transforms (`bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)`).
   - Keep triangle count <= 12,000 for hero characters and <= 5,000 for props (hard gate: 25,000).
3. **Mandatory UV Unwrap & PBR Materials (Blender 5.3 `bpy`)**:
   - Every mesh MUST have a valid UV map (`TEXCOORD_0`), e.g. Smart UV Project (`bpy.ops.uv.smart_project()`).
   - In Blender 5.3, newly created materials already enable node trees (`mat.node_tree.nodes.get("Principled BSDF")`; avoid deprecated `mat.use_nodes = True`). Configure intentional Base Color, Metallic, Roughness, and optional Emission/Normal detail so glTF exports valid `pbrMetallicRoughness`.
4. **Armature Rigging & Skinning (for Characters / Articulated Assets)**:
   - Build clean bone hierarchy in `EDIT` mode (`bpy.ops.object.armature_add(enter_editmode=True)`), naming bones clearly (`Root`, `Spine`, `Head`, `Arm.L`, `Arm.R`, etc.).
   - Parent mesh to armature with `bpy.ops.object.parent_set(type='ARMATURE_AUTO')` (or assign explicit deterministic `vertex_groups` weights for mechanical/robotic parts to avoid heat-map failures on non-manifold parts).
5. **Animations (Multi-Clip Ready)**:
   - Animate pose bones in `POSE` mode at 24/30 fps (`pb.rotation_mode = 'XYZ'`, `pb.keyframe_insert(...)`).
   - Give every Action an explicit name (`Idle`, `Walk`, `Attack`, `Spin`). For multiple animations on one rig, push each Action to its own NLA Track (`arm.animation_data.nla_tracks.new()`) so Godot imports every clip cleanly into `AnimationPlayer`.
6. **Export `.glb` for Godot**:
   - For **static props** (no armature): `bpy.ops.export_scene.gltf(filepath=..., export_format='GLB', export_yup=True, export_apply=True, export_materials='EXPORT')`.
   - For **rigged/skinned meshes** (with Armature): MUST use `export_apply=False` and `export_animations=True` so the Armature modifier and skinning weights are preserved for Godot `Skeleton3D`!
   - Save to `art/exports/<asset_name>.glb`, copy identically to `game/assets/models/<asset_name>.glb`, and update `art/manifest.yaml`.
7. **Mandatory Verification Gate**:
   ```bash
   smitharness-tool blender-verify --repo . --glb art/exports/<asset_name>.glb
   ```
   Confirm `passed: true`, non-zero bounding box, UV + PBR present, expected `animations` listed, and 4-angle preview rendered in `art/previews/<asset_name>.png`.
